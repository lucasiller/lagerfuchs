from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Protocol

from app.domain.enums import AccessLevel, Role


@dataclass(frozen=True)
class Access:
    """Wirksame Rechte eines Benutzers: eine Stufe je Standort.

    `default` gilt für alle Standorte ohne eigenen Eintrag in `sites`.
    Globale Administratoren (Rolle aus dem Verzeichnis) dürfen überall alles.
    """

    global_admin: bool = False
    default: AccessLevel = AccessLevel.NONE
    sites: Mapping[int, AccessLevel] = field(default_factory=dict)

    def level(self, site_id: int) -> AccessLevel:
        if self.global_admin:
            return AccessLevel.ADMIN
        return self.sites.get(site_id, self.default)

    @property
    def max_level(self) -> AccessLevel:
        if self.global_admin:
            return AccessLevel.ADMIN
        return max([self.default, *self.sites.values()])

    def visible(self, all_site_ids: Iterable[int]) -> frozenset[int] | None:
        """Standorte mit mindestens Leserecht; None bedeutet: alle (keine Einschränkung)."""
        if self.global_admin or (not self.sites and self.default >= AccessLevel.READ):
            return None
        return frozenset(i for i in all_site_ids if self.level(i) >= AccessLevel.READ)


@dataclass(frozen=True)
class DirectoryUser:
    """Benutzer, wie ihn der Verzeichnisdienst (AD) liefert."""

    username: str
    dn: str
    display_name: str
    email: str | None
    group_dns: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class CurrentUser:
    """Angemeldeter Benutzer innerhalb der Anwendung."""

    username: str
    display_name: str
    email: str | None
    role: Role
    # Kennung der Server-Sitzung (für Abmelden und Widerruf); nicht Teil der Identität
    session_id: int | None = field(default=None, compare=False)
    # Gruppen bzw. App-Rollen aus dem Verzeichnis (normalisiert) – Grundlage für Lager-Berechtigungen
    groups: tuple[str, ...] = field(default=(), compare=False)
    # Wirksame Rechte je Standort; wird bei jeder Anfrage aus den Regeln berechnet
    access: Access = field(default_factory=Access, compare=False)


class DirectoryPort(Protocol):
    """Port zum Verzeichnisdienst – implementiert in infrastructure/ldap."""

    def authenticate(self, username: str, password: str) -> DirectoryUser | None:
        """Liefert den Benutzer bei korrekten Zugangsdaten, sonst None."""
        ...

    def lookup_groups(self, username: str) -> list[str] | None:
        """Aktuelle Gruppen eines Benutzers ohne Passwortprüfung; None, wenn es das Konto nicht (mehr) gibt."""
        ...


@dataclass(frozen=True)
class EntraIdentity:
    """Angemeldeter Benutzer, wie ihn Microsoft Entra ID im ID-Token liefert."""

    username: str
    display_name: str
    email: str | None
    roles: list[str] = field(default_factory=list)  # App-Rollen
    group_ids: list[str] = field(default_factory=list)  # Objekt-IDs der Gruppen
