"""LDAP/LDAPS-Client für Active Directory (und OpenLDAP im Dev-Betrieb).

Ablauf einer Anmeldung ("search and bind"):
  1. Bind mit dem Dienstkonto, Suche des Benutzers über LDAP_USER_FILTER
  2. Bind mit dem gefundenen DN und dem eingegebenen Passwort (= Passwortprüfung)
  3. Gruppen des Benutzers über LDAP_GROUP_FILTER ermitteln
Passwörter werden weder gespeichert noch geloggt.
"""

import logging
import ssl
from typing import Any

from ldap3 import AUTO_BIND_NO_TLS, AUTO_BIND_TLS_BEFORE_BIND, FIRST, SUBTREE, Connection, Server, ServerPool, Tls
from ldap3.core.exceptions import LDAPBindError, LDAPException, LDAPInvalidCredentialsResult
from ldap3.utils.conv import escape_filter_chars

from app.core.config import Settings
from app.domain.entities import DirectoryUser
from app.domain.errors import DirectoryUnavailableError

logger = logging.getLogger(__name__)


def _first(value: Any) -> str | None:
    if isinstance(value, list | tuple):
        value = value[0] if value else None
    return str(value) if value not in (None, "") else None


class LdapDirectory:
    def __init__(self, settings: Settings) -> None:
        self._s = settings

    # -- Verbindungsaufbau ---------------------------------------------------

    def _tls(self) -> Tls:
        return Tls(
            validate=ssl.CERT_REQUIRED if self._s.ldap_tls_verify else ssl.CERT_NONE,
            ca_certs_file=None if self._s.ldap_ca_cert_pem else (self._s.ldap_ca_cert_file or None),
            ca_certs_data=self._s.ldap_ca_cert_pem or None,
        )

    def _server(self) -> Server | ServerPool:
        servers = []
        for uri in (u.strip() for u in self._s.ldap_uri.split(",") if u.strip()):
            use_ssl = uri.lower().startswith("ldaps://")
            needs_tls = use_ssl or self._s.ldap_use_starttls
            servers.append(Server(uri, use_ssl=use_ssl, tls=self._tls() if needs_tls else None, connect_timeout=5))
        if len(servers) == 1:
            return servers[0]
        # Mehrere Domain Controller: der erste erreichbare wird verwendet
        return ServerPool(servers, pool_strategy=FIRST, active=2, exhaust=30)

    def _connect(self, user: str, password: str) -> Connection:
        return Connection(
            self._server(),
            user=user,
            password=password,
            auto_bind=AUTO_BIND_TLS_BEFORE_BIND if self._s.ldap_use_starttls else AUTO_BIND_NO_TLS,
            read_only=True,
            receive_timeout=10,
            auto_referrals=False,
            raise_exceptions=True,
        )

    @staticmethod
    def _entries(conn: Connection) -> list[dict[str, Any]]:
        # AD liefert bei Suchen ab Domänenwurzel zusätzlich Referrals – nur echte Einträge behalten
        return [e for e in (conn.response or []) if e.get("type") == "searchResEntry"]

    def _find_user(self, service: Connection, username: str) -> dict[str, Any] | None:
        user_filter = self._s.ldap_user_filter.format(username=escape_filter_chars(username))
        service.search(
            self._s.ldap_user_base_dn,
            user_filter,
            search_scope=SUBTREE,
            attributes=[self._s.ldap_attr_display_name, self._s.ldap_attr_mail],
        )
        entries = self._entries(service)
        if len(entries) != 1:
            logger.info("LDAP: Benutzer nicht eindeutig gefunden", extra={"user": username, "hits": len(entries)})
            return None
        return entries[0]

    def _groups(self, service: Connection, user_dn: str) -> list[str]:
        group_filter = self._s.ldap_group_filter.format(user_dn=escape_filter_chars(user_dn))
        service.search(self._s.ldap_group_base_dn, group_filter, search_scope=SUBTREE, attributes=["cn"])
        return [e["dn"] for e in self._entries(service)]

    def check(self) -> dict[str, int]:
        """Verbindungstest: Dienstkonto anmelden und prüfen, dass Benutzer- und Gruppenbasis existieren.
        Wirft LDAPException mit der Ursache; liefert die Zahl der Treffer je Basis (höchstens 5)."""
        service = self._connect(self._s.ldap_bind_dn, self._s.ldap_bind_password)
        try:
            result = {}
            for name, base in (("users", self._s.ldap_user_base_dn), ("groups", self._s.ldap_group_base_dn)):
                service.search(base, "(objectClass=*)", search_scope=SUBTREE, attributes=["cn"], size_limit=5)
                result[name] = len(self._entries(service))
            return result
        finally:
            service.unbind()

    # -- Port-Implementierung ------------------------------------------------

    def lookup_groups(self, username: str) -> list[str] | None:
        """Gruppen eines Benutzers über das Dienstkonto – für die laufende Rollenprüfung.
        Deaktivierte Konten fallen durch den Benutzerfilter und liefern None."""
        try:
            service = self._connect(self._s.ldap_bind_dn, self._s.ldap_bind_password)
        except LDAPException as exc:
            raise DirectoryUnavailableError("Verzeichnisdienst nicht erreichbar") from exc
        try:
            entry = self._find_user(service, username.strip())
            return None if entry is None else self._groups(service, entry["dn"])
        except LDAPException as exc:
            raise DirectoryUnavailableError("Verzeichnisdienst nicht erreichbar") from exc
        finally:
            try:
                service.unbind()
            except LDAPException:
                pass

    def authenticate(self, username: str, password: str) -> DirectoryUser | None:
        username = username.strip()
        # Leeres Passwort würde bei vielen LDAP-Servern als anonymer Bind "erfolgreich" sein
        if not username or not password:
            return None

        try:
            service = self._connect(self._s.ldap_bind_dn, self._s.ldap_bind_password)
        except LDAPException as exc:
            logger.error("LDAP-Dienstkonto-Bind fehlgeschlagen", extra={"error": str(exc)})
            raise DirectoryUnavailableError("Verzeichnisdienst nicht erreichbar") from exc

        try:
            entry = self._find_user(service, username)
            if entry is None:
                return None
            user_dn: str = entry["dn"]
            attrs = entry.get("attributes", {})

            # Passwortprüfung durch Bind als Benutzer
            try:
                self._connect(user_dn, password).unbind()
            except (LDAPBindError, LDAPInvalidCredentialsResult):
                return None

            group_dns = self._groups(service, user_dn)

            return DirectoryUser(
                username=username.lower(),
                dn=user_dn,
                display_name=_first(attrs.get(self._s.ldap_attr_display_name)) or username,
                email=_first(attrs.get(self._s.ldap_attr_mail)),
                group_dns=group_dns,
            )
        except LDAPException as exc:
            logger.error("LDAP-Abfrage fehlgeschlagen", extra={"error": str(exc)})
            raise DirectoryUnavailableError("Verzeichnisdienst nicht erreichbar") from exc
        finally:
            try:
                service.unbind()
            except LDAPException:
                pass
