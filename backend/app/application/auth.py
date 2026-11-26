"""Anmeldung: Prüfung gegen den Verzeichnisdienst und Rollenermittlung aus AD-Gruppen."""

import logging

from app.core.config import Settings
from app.domain.entities import CurrentUser, DirectoryPort, EntraIdentity
from app.domain.enums import Role
from app.domain.errors import AccessDeniedError, AuthenticationError

logger = logging.getLogger(__name__)


def _normalize_dn(dn: str) -> str:
    return ",".join(part.strip() for part in dn.lower().split(","))


def resolve_role(group_dns: list[str], settings: Settings) -> Role | None:
    """Höchste Rolle gewinnt: Administrator > Lagerverwalter > Leser."""
    groups = {_normalize_dn(dn) for dn in group_dns}
    mapping = [
        (settings.ldap_group_admin, Role.ADMIN),
        (settings.ldap_group_manager, Role.MANAGER),
        (settings.ldap_group_reader, Role.READER),
    ]
    for group_dn, role in mapping:
        if group_dn and _normalize_dn(group_dn) in groups:
            return role
    return None


def login(
    directory: DirectoryPort, settings: Settings, username: str, password: str, client_ip: str | None = None
) -> CurrentUser:
    directory_user = directory.authenticate(username, password)
    if directory_user is None:
        logger.warning("Anmeldung fehlgeschlagen", extra={"user": username, "client_ip": client_ip})
        raise AuthenticationError("Benutzername oder Passwort ist falsch")

    role = resolve_role(directory_user.group_dns, settings)
    if role is None:
        logger.warning("Anmeldung ohne Lagerfuchs-Gruppe", extra={"user": username, "client_ip": client_ip})
        raise AccessDeniedError("Für dieses Konto ist keine Lagerfuchs-Rolle hinterlegt")

    user = CurrentUser(
        username=directory_user.username,
        display_name=directory_user.display_name,
        email=directory_user.email,
        role=role,
        groups=tuple(_normalize_dn(dn) for dn in directory_user.group_dns),
    )
    logger.info("Anmeldung erfolgreich", extra={"user": user.username, "role": role.value, "client_ip": client_ip})
    return user


def resolve_entra_role(identity: EntraIdentity, settings: Settings) -> Role | None:
    """Rolle aus App-Rollen oder Gruppen-IDs des Entra-Kontos; die höchste gewinnt."""
    roles = {r.lower() for r in identity.roles}
    groups = {g.lower() for g in identity.group_ids}
    mapping = [
        (settings.entra_role_admin, settings.entra_group_admin, Role.ADMIN),
        (settings.entra_role_manager, settings.entra_group_manager, Role.MANAGER),
        (settings.entra_role_reader, settings.entra_group_reader, Role.READER),
    ]
    for app_role, group_id, role in mapping:
        if (app_role and app_role.lower() in roles) or (group_id and group_id.lower() in groups):
            return role
    return None


def login_entra(identity: EntraIdentity, settings: Settings, client_ip: str | None = None) -> CurrentUser:
    role = resolve_entra_role(identity, settings)
    if role is None:
        logger.warning(
            "Entra-Anmeldung ohne Lagerfuchs-Rolle", extra={"user": identity.username, "client_ip": client_ip}
        )
        raise AccessDeniedError("Für dieses Konto ist keine Lagerfuchs-Rolle hinterlegt")
    user = CurrentUser(
        username=identity.username,
        display_name=identity.display_name,
        email=identity.email,
        role=role,
        # App-Rollen und Gruppen-IDs dienen als "Gruppen" für die Lager-Berechtigungen
        groups=tuple(sorted({value.lower() for value in (*identity.roles, *identity.group_ids)})),
    )
    logger.info(
        "Anmeldung erfolgreich",
        extra={"user": user.username, "role": role.value, "via": "entra", "client_ip": client_ip},
    )
    return user
