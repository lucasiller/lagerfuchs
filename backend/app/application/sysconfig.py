"""Systemkonfiguration aus der Weboberfläche: Anmeldung (LDAP, Entra), Sitzungen, Anmeldehinweis.

Schichten
  1. Die .env liefert die Grundwerte – und alles, was der Server zum Starten braucht
     (Datenbank, Geheimnisse, Servername). Das bleibt bewusst außerhalb der Oberfläche.
  2. Werte aus der Oberfläche liegen in der Datenbank (app_settings, Schlüssel "system_config")
     und überschreiben die .env-Werte. Passwörter und Schlüssel werden dabei verschlüsselt
     gespeichert; der Schlüssel dafür wird aus JWT_SECRET abgeleitet und liegt nur in der .env.

Schutz vor dem Aussperren
  - Vor dem Speichern wird die neue Konfiguration geprüft und gegen den Verzeichnisdienst
    getestet; schlägt der Test fehl, wird nicht gespeichert (außer ausdrücklich erzwungen).
  - SYSTEM_CONFIG_LOCKED=true in der .env ignoriert alle Werte aus der Oberfläche.
  - `python -m app.cli config-reset` löscht sie.
"""

import base64
import hashlib
import logging
import time
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from ldap3.core.exceptions import LDAPException, LDAPSizeLimitExceededResult
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.application import audit, localadmin
from app.application.auth import resolve_role
from app.core.config import Settings, get_settings
from app.domain.entities import CurrentUser
from app.domain.errors import DomainError, RuleViolationError
from app.infrastructure.db.models import AppSetting
from app.infrastructure.entra.client import check_entra
from app.infrastructure.ldap.client import LdapDirectory

logger = logging.getLogger(__name__)

STORAGE_KEY = "system_config"

# Was sich in der Oberfläche einstellen lässt
EDITABLE_FIELDS = (
    "auth_mode",
    "ldap_uri",
    "ldap_use_starttls",
    "ldap_tls_verify",
    "ldap_ca_cert_pem",
    "ldap_bind_dn",
    "ldap_bind_password",
    "ldap_user_base_dn",
    "ldap_user_filter",
    "ldap_group_base_dn",
    "ldap_group_filter",
    "ldap_attr_display_name",
    "ldap_attr_mail",
    "ldap_group_admin",
    "ldap_group_manager",
    "ldap_group_reader",
    "entra_tenant_id",
    "entra_client_id",
    "entra_client_secret",
    "entra_redirect_uri",
    "entra_login_prompt",
    "entra_role_admin",
    "entra_role_manager",
    "entra_role_reader",
    "entra_group_admin",
    "entra_group_manager",
    "entra_group_reader",
    "session_idle_minutes",
    "session_max_hours",
    "session_recheck_minutes",
    "cookie_samesite",
    "login_notice",
    "local_admin_networks",
)
SECRET_FIELDS = ("ldap_bind_password", "entra_client_secret")

CACHE_SECONDS = 10.0
_cache: tuple[float, Settings] | None = None


def _fernet() -> Fernet:
    digest = hashlib.sha256(b"lagerfuchs-system-config:" + get_settings().jwt_secret.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _load_raw(db: Session) -> dict[str, Any]:
    row = db.get(AppSetting, STORAGE_KEY)
    return dict(row.value) if row is not None and isinstance(row.value, dict) else {}


def load_overrides(db: Session) -> dict[str, Any]:
    """Werte aus der Oberfläche, Geheimnisse entschlüsselt."""
    values = {k: v for k, v in _load_raw(db).items() if k in EDITABLE_FIELDS}
    for field in SECRET_FIELDS:
        if field in values:
            try:
                values[field] = _fernet().decrypt(str(values[field]).encode()).decode()
            except InvalidToken:
                # JWT_SECRET wurde geändert: Das gespeicherte Geheimnis ist nicht mehr lesbar
                logger.error(
                    "Gespeichertes Geheimnis nicht entschlüsselbar – bitte neu eintragen", extra={"field": field}
                )
                del values[field]
    return values


def _merge(overrides: dict[str, Any]) -> Settings:
    """.env-Werte mit den Werten aus der Oberfläche; durchläuft alle Prüfungen von Settings."""
    return Settings(**{**get_settings().model_dump(), **overrides})


def effective(db: Session) -> Settings:
    """Die wirksame Konfiguration. Kurz zwischengespeichert, damit nicht jede Anfrage sie neu baut;
    mehrere Serverprozesse übernehmen eine Änderung spätestens nach CACHE_SECONDS."""
    global _cache
    env = get_settings()
    if env.system_config_locked:
        return env
    if _cache is not None and time.monotonic() - _cache[0] < CACHE_SECONDS:
        return _cache[1]
    try:
        overrides = load_overrides(db)
        settings = _merge(overrides) if overrides else env
    except (ValidationError, ValueError) as exc:
        logger.error("Gespeicherte Systemkonfiguration ist ungültig – es gilt die .env", extra={"error": str(exc)})
        settings = env
    _cache = (time.monotonic(), settings)
    return settings


def invalidate_cache() -> None:
    global _cache
    _cache = None


def describe(db: Session) -> dict[str, Any]:
    """Für die Oberfläche: wirksame Werte (Geheimnisse nur als "gesetzt"), ihre Herkunft, Sperre."""
    env = get_settings()
    overrides = {} if env.system_config_locked else load_overrides(db)
    current = effective(db)
    values: dict[str, Any] = {}
    for field in EDITABLE_FIELDS:
        value = getattr(current, field)
        values[field] = bool(value) if field in SECRET_FIELDS else value
    return {
        "values": values,
        "from_ui": sorted(overrides),
        "locked": env.system_config_locked,
        "callback_url": current.entra_callback_url,
        "production": env.is_production,
    }


def candidate(db: Session, changes: dict[str, Any]) -> tuple[Settings, dict[str, Any]]:
    """Baut aus den Änderungen die künftige Konfiguration und prüft sie formal."""
    unknown = sorted(set(changes) - set(EDITABLE_FIELDS))
    if unknown:
        raise RuleViolationError(f"Nicht einstellbar: {', '.join(unknown)}")
    overrides = load_overrides(db)
    for field, value in changes.items():
        if field in SECRET_FIELDS and value in ("", None, True, False):
            continue  # leer = gespeichertes Geheimnis behalten
        overrides[field] = value.strip() if isinstance(value, str) and field != "ldap_ca_cert_pem" else value
    try:
        return _merge(overrides), overrides
    except ValidationError as exc:
        messages = "; ".join(str(e["msg"]).removeprefix("Value error, ") for e in exc.errors())
        raise RuleViolationError(messages) from exc


# --- Verbindungstests --------------------------------------------------------------------


def _check(name: str, ok: bool, detail: str = "") -> dict[str, Any]:
    return {"name": name, "ok": ok, "detail": detail}


def run_checks(settings: Settings, username: str | None = None, password: str | None = None) -> list[dict[str, Any]]:
    """Prüft die Konfiguration gegen Verzeichnisdienst und Microsoft. Speichert nichts."""
    checks: list[dict[str, Any]] = []
    if settings.ldap_enabled:
        checks.extend(_ldap_checks(settings, username, password))
    if settings.entra_enabled:
        checks.extend(_check(f"Entra: {name}", ok, detail) for name, ok, detail in check_entra(settings))
        if not (settings.entra_role_admin or settings.entra_group_admin):
            checks.append(
                _check("Entra: Administrator-Rolle hinterlegt", False, "Ohne sie kann sich kein Administrator anmelden")
            )
    return checks


def _ldap_checks(settings: Settings, username: str | None, password: str | None) -> list[dict[str, Any]]:
    checks = []
    directory = LdapDirectory(settings)
    try:
        counts = directory.check()
    except LDAPSizeLimitExceededResult:
        counts = {"users": 5, "groups": 5}
    except LDAPException as exc:
        text = str(exc)
        if "invalidCredentials" in text:
            reason = "Dienstkonto oder Passwort falsch"
        elif "certificate" in text.lower() or "ssl" in text.lower():
            reason = "TLS-Fehler: Zertifikat nicht vertrauenswürdig oder Hostname passt nicht zum Zertifikat"
        elif "noSuchObject" in text:
            reason = "Benutzer- oder Gruppenbasis existiert nicht"
        else:
            reason = "Server nicht erreichbar oder Verbindung abgelehnt"
        return [_check("LDAP: Verbindung und Dienstkonto", False, f"{reason} ({text[:160]})")]
    checks.append(_check("LDAP: Verbindung und Dienstkonto", True, settings.ldap_uri))
    checks.append(_check("LDAP: Benutzerbasis enthält Einträge", counts["users"] > 0, settings.ldap_user_base_dn))
    checks.append(_check("LDAP: Gruppenbasis enthält Einträge", counts["groups"] > 0, settings.ldap_group_base_dn))
    checks.append(
        _check(
            "LDAP: Administrator-Gruppe hinterlegt",
            bool(settings.ldap_group_admin),
            settings.ldap_group_admin or "Ohne sie kann sich kein Administrator anmelden",
        )
    )

    if username:
        try:
            if password:
                user = directory.authenticate(username, password)
                groups = user.group_dns if user else None
                checks.append(
                    _check(
                        f"LDAP: Anmeldung als {username}",
                        user is not None,
                        "" if user else "Benutzer nicht gefunden oder Passwort falsch",
                    )
                )
            else:
                groups = directory.lookup_groups(username)
                checks.append(
                    _check(
                        f"LDAP: Benutzer {username} gefunden",
                        groups is not None,
                        "" if groups is not None else "Kein Treffer mit dem Benutzerfilter",
                    )
                )
            if groups is not None:
                role = resolve_role(groups, settings)
                labels = {"admin": "Administrator", "manager": "Lagerverwalter", "reader": "Leser"}
                checks.append(
                    _check(
                        f"LDAP: Rolle von {username}",
                        role is not None,
                        labels[role.value]
                        if role
                        else f"Keine der drei Lagerfuchs-Gruppen ({len(groups)} Gruppen gefunden)",
                    )
                )
        except DomainError as exc:
            checks.append(_check(f"LDAP: Benutzer {username}", False, exc.message))
    return checks


# --- Speichern ---------------------------------------------------------------------------


def save(db: Session, admin: CurrentUser, changes: dict[str, Any], *, force: bool = False) -> list[dict[str, Any]]:
    """Prüft, testet und speichert. Liefert die Testergebnisse; bei Fehlschlag wird nichts gespeichert."""
    if get_settings().system_config_locked:
        raise RuleViolationError("Die Konfiguration ist per SYSTEM_CONFIG_LOCKED in der .env gesperrt")
    settings, overrides = candidate(db, changes)
    before = effective(db)
    if settings.auth_mode == "local" and before.auth_mode != "local" and not localadmin.is_enabled(db):
        raise RuleViolationError("Ohne eingerichteten lokalen Administrator könnte sich danach niemand mehr anmelden")

    # Nur testen, wenn sich an der Anmeldung etwas ändert
    auth_changed = any(
        getattr(before, f) != getattr(settings, f)
        for f in EDITABLE_FIELDS
        if f.startswith(("auth_", "ldap_", "entra_"))
    )
    checks = run_checks(settings) if auth_changed else []
    if not force and any(not c["ok"] for c in checks):
        return checks

    stored = dict(overrides)
    for field in SECRET_FIELDS:
        if field in stored:
            stored[field] = _fernet().encrypt(str(stored[field]).encode()).decode()
    row = db.get(AppSetting, STORAGE_KEY)
    if row is None:
        db.add(AppSetting(key=STORAGE_KEY, value=stored))
    else:
        row.value = stored

    # Audit: was sich geändert hat – Geheimnisse nur als "geändert", nie im Klartext
    diff = {}
    for field in EDITABLE_FIELDS:
        old, new = getattr(before, field), getattr(settings, field)
        if old != new:
            diff[field] = (
                "geändert" if field in SECRET_FIELDS or field == "ldap_ca_cert_pem" else {"old": old, "new": new}
            )
    if diff:
        audit.record(db, admin, "update", "system_config", None, {**diff, "forced": force} if force else diff)
    db.commit()
    invalidate_cache()
    return checks


def reset(db: Session, admin: CurrentUser | None = None) -> bool:
    """Verwirft alle Werte aus der Oberfläche – es gilt wieder die .env."""
    row = db.get(AppSetting, STORAGE_KEY)
    if row is None:
        return False
    if admin is not None:
        audit.record(db, admin, "reset", "system_config", None, {"fields": sorted(row.value)})
    db.delete(row)
    db.commit()
    invalidate_cache()
    return True
