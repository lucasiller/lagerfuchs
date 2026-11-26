"""Systemkonfiguration und Systemstatus (nur Administratoren)."""

import logging
import socket
import ssl
from datetime import UTC, datetime
from typing import Any

from cryptography import x509
from fastapi import APIRouter, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text

from app import __version__
from app.api.deps import AdminUser, AppSettings, DbSession
from app.application import localadmin, sessions, sysconfig
from app.core.config import get_settings
from app.infrastructure.db.models import Article, AuditLog, StockMovement

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/system", tags=["System"])


class CheckOut(BaseModel):
    name: str
    ok: bool
    detail: str


class ConfigOut(BaseModel):
    values: dict[str, Any]
    from_ui: list[str]
    locked: bool
    callback_url: str
    production: bool


class ConfigSave(BaseModel):
    values: dict[str, Any] = Field(description="Nur die geänderten Felder; leere Geheimnisse bleiben unverändert")
    force: bool = Field(default=False, description="Auch bei fehlgeschlagenem Verbindungstest speichern")


class ConfigSaveOut(BaseModel):
    saved: bool
    checks: list[CheckOut]
    config: ConfigOut


class ConfigTest(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    username: str | None = Field(default=None, max_length=120)
    password: str | None = Field(default=None, max_length=256)


@router.get("/config", response_model=ConfigOut, summary="Wirksame Systemkonfiguration (Geheimnisse ausgeblendet)")
def get_config(db: DbSession, _: AdminUser) -> ConfigOut:
    return ConfigOut(**sysconfig.describe(db))


@router.post("/config/test", response_model=list[CheckOut], summary="Konfiguration testen, ohne zu speichern")
def test_config(body: ConfigTest, db: DbSession, _: AdminUser) -> list[CheckOut]:
    settings, _overrides = sysconfig.candidate(db, body.values)
    return [CheckOut(**c) for c in sysconfig.run_checks(settings, body.username or None, body.password or None)]


@router.put("/config", response_model=ConfigSaveOut, summary="Systemkonfiguration speichern (mit Verbindungstest)")
def save_config(body: ConfigSave, db: DbSession, admin: AdminUser) -> ConfigSaveOut:
    checks = sysconfig.save(db, admin, body.values, force=body.force)
    saved = body.force or all(c["ok"] for c in checks)
    return ConfigSaveOut(
        saved=saved, checks=[CheckOut(**c) for c in checks], config=ConfigOut(**sysconfig.describe(db))
    )


@router.delete("/config", status_code=status.HTTP_204_NO_CONTENT, summary="Auf die Werte der .env zurücksetzen")
def reset_config(db: DbSession, admin: AdminUser) -> None:
    sysconfig.reset(db, admin)


def _certificate(host: str) -> dict[str, Any] | None:
    """Zertifikat des Reverse Proxys lesen (im Docker-Netz), um das Ablaufdatum anzuzeigen."""
    try:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE  # nur lesen, nicht vertrauen
        with socket.create_connection(("proxy", 443), timeout=3) as sock:
            with context.wrap_socket(sock, server_hostname=host) as tls:
                der = tls.getpeercert(binary_form=True)
        cert = x509.load_der_x509_certificate(der)
        expires = cert.not_valid_after_utc
        return {
            "subject": cert.subject.rfc4514_string(),
            "issuer": cert.issuer.rfc4514_string(),
            "expires_at": expires,
            "days_left": (expires - datetime.now(UTC)).days,
        }
    except Exception as exc:  # noqa: BLE001 – reine Anzeige, darf nie stören
        logger.info("Zertifikat des Proxys nicht lesbar", extra={"error": str(exc)})
        return None


@router.get("/status", summary="Systemstatus")
def system_status(db: DbSession, settings: AppSettings, _: AdminUser) -> dict[str, Any]:
    env = get_settings()
    last_movement = db.scalar(select(func.max(StockMovement.created_at)))
    return {
        "version": __version__,
        "environment": env.app_env,
        "server_name": env.server_name,
        "server_time": datetime.now(UTC),
        "database": {
            "version": db.scalar(text("SHOW server_version")),
            "schema": db.scalar(text("SELECT version_num FROM alembic_version")),
            "size_mb": round((db.scalar(text("SELECT pg_database_size(current_database())")) or 0) / 1_048_576, 1),
            "user": db.scalar(text("SELECT current_user")),
            "restricted_user": bool(env.db_app_user),
        },
        "counts": {
            "articles": db.scalar(select(func.count(Article.id))) or 0,
            "movements": db.scalar(select(func.count(StockMovement.id))) or 0,
            "audit_entries": db.scalar(select(func.count(AuditLog.id))) or 0,
            "active_sessions": len(sessions.list_active(db, settings)),
        },
        "last_movement_at": last_movement,
        "auth": {
            "mode": settings.auth_mode,
            "ldap": settings.ldap_enabled,
            "entra": settings.entra_enabled,
            "configured_in_ui": bool(sysconfig.describe(db)["from_ui"]),
            "locked": env.system_config_locked,
        },
        "api_docs": env.docs_enabled,
        "certificate": _certificate(env.server_name),
    }


# --- Lokaler Administrator ----------------------------------------------------------


class LocalAdminOut(BaseModel):
    enabled: bool
    username: str
    updated_at: str | None
    updated_by: str | None
    locked_until: str | None
    networks: str
    min_password_length: int


class LocalAdminIn(BaseModel):
    username: str = Field(default="admin", max_length=40)
    password: str = Field(max_length=256)


@router.get("/local-admin", response_model=LocalAdminOut, summary="Status des lokalen Administrators")
def get_local_admin(db: DbSession, settings: AppSettings, _: AdminUser) -> LocalAdminOut:
    return LocalAdminOut(**localadmin.describe(db, settings))


@router.put(
    "/local-admin", response_model=LocalAdminOut, summary="Lokalen Administrator einrichten oder Passwort ändern"
)
def put_local_admin(body: LocalAdminIn, db: DbSession, settings: AppSettings, admin: AdminUser) -> LocalAdminOut:
    localadmin.set_password(db, admin, username=body.username, password=body.password)
    return LocalAdminOut(**localadmin.describe(db, settings))


@router.delete("/local-admin", status_code=status.HTTP_204_NO_CONTENT, summary="Lokalen Administrator deaktivieren")
def delete_local_admin(db: DbSession, admin: AdminUser) -> None:
    localadmin.disable(db, admin)
