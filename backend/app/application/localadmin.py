"""Lokaler Administrator – ein einzelnes Konto, das nicht aus dem Verzeichnis kommt.

Zweck
  - Ersteinrichtung: anmelden, bevor LDAP oder Entra konfiguriert sind.
  - Notfallzugang ("Break Glass"): anmelden, wenn Entra, der Anwendungsproxy oder das AD
    gestört sind oder eine falsche Anmeldekonfiguration alle ausgesperrt hat.
Alle regulären Benutzer kommen weiterhin aus dem Verzeichnis.

Schutz
  - Das Konto existiert erst, wenn ein Passwort gesetzt wurde (Oberfläche oder
    `python -m app.cli local-admin`). Ohne Passwort gibt es keine lokale Anmeldung.
  - Das Passwort wird nur als scrypt-Hash gespeichert, mindestens 14 Zeichen.
  - Nach 5 Fehlversuchen ist das Konto 15 Minuten gesperrt (zusätzlich zum Limit am Proxy).
  - LOCAL_ADMIN_NETWORKS beschränkt die Anmeldung auf bestimmte Netze, z. B. das Admin-Netz.
  - Jede Anmeldung und jede Änderung steht im Audit-Trail.
"""

import base64
import hashlib
import hmac
import ipaddress
import logging
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.application import audit
from app.core.config import Settings
from app.domain.entities import Access, CurrentUser
from app.domain.enums import AccessLevel, Role
from app.domain.errors import AccessDeniedError, AuthenticationError, RuleViolationError
from app.infrastructure.db.models import AppSetting

logger = logging.getLogger(__name__)

STORAGE_KEY = "local_admin"
MIN_PASSWORD_LENGTH = 14
MAX_FAILURES = 5
LOCK_MINUTES = 15
SCRYPT = {"n": 2**15, "r": 8, "p": 1}


def _hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, maxmem=64 * 1024 * 1024, **SCRYPT)
    return "scrypt${n}${r}${p}${salt}${digest}".format(
        **SCRYPT, salt=base64.b64encode(salt).decode(), digest=base64.b64encode(digest).decode()
    )


def _verify(password: str, stored: str) -> bool:
    try:
        _algo, n, r, p, salt, digest = stored.split("$")
        candidate = hashlib.scrypt(
            password.encode(),
            salt=base64.b64decode(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=32,
            maxmem=64 * 1024 * 1024,
        )
        return hmac.compare_digest(candidate, base64.b64decode(digest))
    except (ValueError, TypeError):
        return False


def _row(db: Session) -> AppSetting | None:
    return db.get(AppSetting, STORAGE_KEY)


def _state(db: Session) -> dict[str, Any]:
    row = _row(db)
    return dict(row.value) if row is not None and isinstance(row.value, dict) else {}


def is_enabled(db: Session) -> bool:
    return bool(_state(db).get("password_hash"))


def describe(db: Session, settings: Settings) -> dict[str, Any]:
    state = _state(db)
    locked_until = state.get("locked_until")
    return {
        "enabled": bool(state.get("password_hash")),
        "username": state.get("username") or "admin",
        "updated_at": state.get("updated_at"),
        "updated_by": state.get("updated_by"),
        "locked_until": locked_until
        if locked_until and datetime.fromisoformat(locked_until) > datetime.now(UTC)
        else None,
        "networks": settings.local_admin_networks,
        "min_password_length": MIN_PASSWORD_LENGTH,
    }


def set_password(db: Session, actor: CurrentUser | None, *, username: str, password: str) -> None:
    """Legt das Konto an bzw. ändert Name und Passwort. actor=None: Aufruf von der Kommandozeile."""
    username = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,39}", username):
        raise RuleViolationError("Der Anmeldename braucht 3–40 Zeichen: Kleinbuchstaben, Ziffern, Punkt, Bindestrich")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise RuleViolationError(f"Das Passwort braucht mindestens {MIN_PASSWORD_LENGTH} Zeichen")
    if password.lower() in (username, "lagerfuchs-admin-1234") or len(set(password)) < 6:
        raise RuleViolationError("Das Passwort ist zu einfach")

    value = {
        "username": username,
        "password_hash": _hash(password),
        "failures": 0,
        "locked_until": None,
        "updated_at": datetime.now(UTC).isoformat(),
        "updated_by": actor.username if actor else "kommandozeile",
    }
    row = _row(db)
    created = row is None or not row.value.get("password_hash")
    if row is None:
        db.add(AppSetting(key=STORAGE_KEY, value=value))
    else:
        row.value = value
    if actor is not None:
        audit.record(db, actor, "create" if created else "update", "local_admin", None, {"username": username})
    db.commit()
    logger.info("Lokaler Administrator eingerichtet", extra={"user": username, "by": value["updated_by"]})


def disable(db: Session, actor: CurrentUser | None) -> bool:
    row = _row(db)
    if row is None:
        return False
    if actor is not None:
        audit.record(db, actor, "delete", "local_admin", None, {"username": row.value.get("username")})
    db.delete(row)
    db.commit()
    logger.info("Lokaler Administrator deaktiviert", extra={"by": actor.username if actor else "kommandozeile"})
    return True


def _network_allowed(client_ip: str | None, networks: str) -> bool:
    entries = [n for n in re.split(r"[,\s]+", networks) if n]
    if not entries:
        return True
    try:
        address = ipaddress.ip_address(client_ip or "")
        return any(address in ipaddress.ip_network(entry, strict=False) for entry in entries)
    except ValueError:
        return False


def try_login(
    db: Session, settings: Settings, username: str, password: str, client_ip: str | None
) -> CurrentUser | None:
    """Liefert den lokalen Administrator bei korrekter Anmeldung.

    None bedeutet: Der Name gehört nicht zum lokalen Konto – die Anmeldung geht ans Verzeichnis.
    Gehört der Name zum lokalen Konto, wird er ausschließlich hier geprüft.
    """
    row = _row(db)
    state = dict(row.value) if row is not None else {}
    if not state.get("password_hash") or username.strip().lower() != state.get("username"):
        return None

    name = state["username"]
    if not _network_allowed(client_ip, settings.local_admin_networks):
        logger.warning("Lokale Anmeldung aus nicht erlaubtem Netz", extra={"user": name, "client_ip": client_ip})
        raise AccessDeniedError("Die lokale Anmeldung ist von dieser Adresse aus nicht erlaubt")

    now = datetime.now(UTC)
    locked_until = state.get("locked_until")
    if locked_until and datetime.fromisoformat(locked_until) > now:
        raise AuthenticationError("Das lokale Konto ist nach mehreren Fehlversuchen vorübergehend gesperrt")

    if not _verify(password, state["password_hash"]):
        state["failures"] = int(state.get("failures") or 0) + 1
        if state["failures"] >= MAX_FAILURES:
            state["locked_until"] = (now + timedelta(minutes=LOCK_MINUTES)).isoformat()
            state["failures"] = 0
            logger.warning("Lokales Konto gesperrt", extra={"user": name, "client_ip": client_ip})
        row.value = state
        flag_modified(row, "value")
        db.commit()
        logger.warning("Lokale Anmeldung fehlgeschlagen", extra={"user": name, "client_ip": client_ip})
        raise AuthenticationError("Benutzername oder Passwort ist falsch")

    user = CurrentUser(
        username=name,
        display_name="Lokaler Administrator",
        email=None,
        role=Role.ADMIN,
        access=Access(global_admin=True, default=AccessLevel.ADMIN),
    )
    if state.get("failures") or state.get("locked_until"):
        state["failures"], state["locked_until"] = 0, None
        row.value = state
        flag_modified(row, "value")
    # Die Nutzung des Notfallkontos soll auffallen: immer ein Audit-Eintrag
    audit.record(db, user, "login", "local_admin", None, {"client_ip": client_ip})
    db.commit()
    logger.warning("Anmeldung als lokaler Administrator", extra={"user": name, "client_ip": client_ip})
    return user
