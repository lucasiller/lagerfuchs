"""Gemeinsame FastAPI-Dependencies: Session, angemeldeter Benutzer, Rollenprüfung."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.application import access, sessions, sysconfig
from app.core.config import Settings
from app.domain.entities import CurrentUser, DirectoryPort
from app.domain.enums import Role
from app.infrastructure.db.session import get_db
from app.infrastructure.entra.client import EntraClient
from app.infrastructure.ldap.client import LdapDirectory

# "__Host-": Der Browser akzeptiert das Cookie nur mit Secure, Path=/ und ohne Domain –
# es kann also weder über HTTP noch von einer Subdomain gesetzt oder überschrieben werden.
SESSION_COOKIE = "__Host-lagerfuchs_session"

DbSession = Annotated[Session, Depends(get_db)]


def get_effective_settings(db: DbSession) -> Settings:
    """Wirksame Konfiguration: .env plus die Werte, die Administratoren in der Oberfläche gesetzt haben."""
    return sysconfig.effective(db)


AppSettings = Annotated[Settings, Depends(get_effective_settings)]


def get_directory(settings: AppSettings) -> DirectoryPort:
    return LdapDirectory(settings)


def get_entra_client(settings: AppSettings) -> EntraClient:
    return EntraClient(settings)


def set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    """HttpOnly: für JavaScript unsichtbar (kein Diebstahl per XSS). SameSite schützt vor CSRF;
    für den Teams-Tab (eingebettet in eine fremde Seite) ist SameSite=None mit Partitioned nötig."""
    parts = [
        f"{SESSION_COOKIE}={token}",
        "Path=/",
        "HttpOnly",
        "Secure",
        f"Max-Age={settings.session_max_hours * 3600}",
        f"SameSite={settings.cookie_samesite.capitalize()}",
    ]
    if settings.cookie_samesite == "none":
        parts.append("Partitioned")
    response.headers.append("set-cookie", "; ".join(parts))


def clear_session_cookie(response: Response, settings: Settings) -> None:
    parts = [
        f"{SESSION_COOKIE}=",
        "Path=/",
        "HttpOnly",
        "Secure",
        "Max-Age=0",
        f"SameSite={settings.cookie_samesite.capitalize()}",
    ]
    if settings.cookie_samesite == "none":
        parts.append("Partitioned")
    response.headers.append("set-cookie", "; ".join(parts))


def get_current_user(
    request: Request,
    db: DbSession,
    settings: AppSettings,
    directory: Annotated[DirectoryPort, Depends(get_directory)],
) -> CurrentUser:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Nicht angemeldet")
    user = sessions.resolve(db, token, settings, directory)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sitzung ungültig oder abgelaufen")
    return user


def require_roles(*roles: Role) -> Callable[[CurrentUser], CurrentUser]:
    def dependency(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Keine Berechtigung für diese Aktion")
        return user

    return dependency


# Leser, Lagerverwalter und Administratoren
AnyUser = Annotated[CurrentUser, Depends(get_current_user)]
# Lagerverwalter und Administratoren
ManagerUser = Annotated[CurrentUser, Depends(require_roles(Role.ADMIN, Role.MANAGER))]
# nur Administratoren
AdminUser = Annotated[CurrentUser, Depends(require_roles(Role.ADMIN))]


def get_visible_sites(db: DbSession, user: AnyUser) -> frozenset[int] | None:
    """Standorte, die der Benutzer sehen darf (None = alle) – für alle lesenden Abfragen."""
    return access.visible_sites(db, user)


VisibleSites = Annotated[frozenset[int] | None, Depends(get_visible_sites)]
