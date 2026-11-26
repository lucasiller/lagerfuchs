"""Konfiguration ausschließlich über Umgebungsvariablen (12-Factor).

Entwicklung, On-Premises-Produktion und Azure unterscheiden sich nur durch die Werte in der .env.
"""

from functools import lru_cache
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    app_env: Literal["development", "production"] = "development"
    log_level: str = "INFO"
    server_name: str = "localhost"

    # Datenbank
    db_host: str = "db"
    db_port: int = 5432
    postgres_db: str = "lagerfuchs"
    postgres_user: str = "lagerfuchs"
    postgres_password: str = ""
    # Eigener, eingeschränkter Datenbankbenutzer der Anwendung (leer = Hauptbenutzer, nur für Entwicklung)
    db_app_user: str = ""
    db_app_password: str = ""

    # Geheimnis zum Signieren kurzlebiger Anmeldezustände (Entra-Anmeldung)
    jwt_secret: str

    # Sitzungen (serverseitig gespeichert, im Browser nur ein HttpOnly-Cookie)
    session_idle_minutes: int = 120  # Abmeldung nach Inaktivität
    session_max_hours: int = 12  # absolute Höchstdauer
    session_recheck_minutes: int = 15  # Rollenprüfung gegen das AD (nur LDAP-Sitzungen)
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"  # "none" nur für den Teams-Tab

    # Netze (CIDR), aus denen sich der lokale Administrator anmelden darf; leer = von überall
    local_admin_networks: str = ""

    # Hinweistext auf der Anmeldeseite (z. B. "Nur für den Dienstgebrauch")
    login_notice: str = ""

    # true: Einstellungen aus der Weboberfläche werden ignoriert, es gilt nur die .env (Notfallschalter)
    system_config_locked: bool = False

    # Swagger/OpenAPI: leer = in Entwicklung an, in Produktion aus
    api_docs_enabled: bool | None = None

    @field_validator("api_docs_enabled", mode="before")
    @classmethod
    def _empty_is_default(cls, value: object) -> object:
        # "API_DOCS_ENABLED=" in der .env bedeutet: Standardverhalten
        return None if value == "" else value

    # Anmeldeverfahren: ldap (Active Directory), entra (Microsoft Entra ID), both – oder local:
    # nur der lokale Administrator, für die Ersteinrichtung, bevor AD- oder Entra-Werte vorliegen
    auth_mode: Literal["ldap", "entra", "both", "local"] = "ldap"

    # LDAP / Active Directory
    ldap_uri: str = ""  # mehrere Server kommagetrennt
    ldap_use_starttls: bool = False
    ldap_tls_verify: bool = True
    ldap_ca_cert_file: str = ""
    # CA-Zertifikat(e) als PEM-Text – Alternative zur Datei, damit es sich in der Oberfläche pflegen lässt
    ldap_ca_cert_pem: str = ""
    ldap_bind_dn: str = ""
    ldap_bind_password: str = ""
    ldap_user_base_dn: str = ""
    ldap_user_filter: str = "(sAMAccountName={username})"
    ldap_group_base_dn: str = ""
    ldap_group_filter: str = "(&(objectClass=group)(member={user_dn}))"
    ldap_attr_display_name: str = "displayName"
    ldap_attr_mail: str = "mail"
    ldap_group_admin: str = ""
    ldap_group_manager: str = ""
    ldap_group_reader: str = ""

    # Microsoft Entra ID (OpenID Connect)
    entra_tenant_id: str = ""
    entra_client_id: str = ""
    entra_client_secret: str = ""
    # leer = https://<SERVER_NAME>/api/v1/auth/entra/callback
    entra_redirect_uri: str = ""
    # select_account = Kontoauswahl bei jeder Anmeldung; leer = bestehende Microsoft-Sitzung still
    # weiterverwenden (sinnvoll hinter dem Entra-Anwendungsproxy, der schon angemeldet hat)
    entra_login_prompt: Literal["select_account", "login", ""] = "select_account"
    # Rollen über App-Rollen der App-Registrierung (empfohlen) …
    entra_role_admin: str = "Lagerfuchs.Admin"
    entra_role_manager: str = "Lagerfuchs.Manager"
    entra_role_reader: str = "Lagerfuchs.Reader"
    # … und/oder über Objekt-IDs von Entra-Gruppen (Claim "groups")
    entra_group_admin: str = ""
    entra_group_manager: str = ""
    entra_group_reader: str = ""

    @property
    def ldap_enabled(self) -> bool:
        return self.auth_mode in ("ldap", "both")

    @property
    def entra_enabled(self) -> bool:
        return self.auth_mode in ("entra", "both")

    @property
    def entra_callback_url(self) -> str:
        return self.entra_redirect_uri or f"https://{self.server_name}/api/v1/auth/entra/callback"

    @model_validator(mode="after")
    def _check(self) -> "Settings":
        if self.ldap_enabled:
            required = {
                "LDAP_URI": self.ldap_uri,
                "LDAP_BIND_DN": self.ldap_bind_dn,
                "LDAP_BIND_PASSWORD": self.ldap_bind_password,
                "LDAP_USER_BASE_DN": self.ldap_user_base_dn,
                "LDAP_GROUP_BASE_DN": self.ldap_group_base_dn,
            }
            missing = [name for name, value in required.items() if not value]
            if missing:
                raise ValueError(f"AUTH_MODE={self.auth_mode} benötigt: {', '.join(missing)}")
        if self.entra_enabled:
            required = {
                "ENTRA_TENANT_ID": self.entra_tenant_id,
                "ENTRA_CLIENT_ID": self.entra_client_id,
                "ENTRA_CLIENT_SECRET": self.entra_client_secret,
            }
            missing = [name for name, value in required.items() if not value]
            if missing:
                raise ValueError(f"AUTH_MODE={self.auth_mode} benötigt: {', '.join(missing)}")

        if self.app_env == "production":
            if len(self.jwt_secret) < 32 or "BITTE-AENDERN" in self.jwt_secret:
                raise ValueError("JWT_SECRET muss in Produktion ein zufälliger Wert mit >= 32 Zeichen sein")
            if not self.db_app_user or not self.db_app_password or "BITTE-AENDERN" in self.db_app_password:
                raise ValueError("In Produktion sind DB_APP_USER und DB_APP_PASSWORD erforderlich")
            if self.ldap_enabled:
                encrypted = self.ldap_use_starttls or all(
                    uri.strip().lower().startswith("ldaps://") for uri in self.ldap_uri.split(",")
                )
                if not encrypted:
                    raise ValueError("In Produktion ist LDAPS (ldaps://) oder StartTLS erforderlich")
                if not self.ldap_tls_verify:
                    raise ValueError("LDAP_TLS_VERIFY darf in Produktion nicht deaktiviert sein")
        return self

    @property
    def docs_enabled(self) -> bool:
        return (not self.is_production) if self.api_docs_enabled is None else self.api_docs_enabled

    def _url(self, username: str, password: str) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=username,
            password=password,
            host=self.db_host,
            port=self.db_port,
            database=self.postgres_db,
        )

    @property
    def owner_database_url(self) -> URL:
        """Hauptbenutzer: nur für Migrationen und die Rechtevergabe."""
        return self._url(self.postgres_user, self.postgres_password)

    @property
    def database_url(self) -> URL:
        """Verbindung der Anwendung – mit dem eingeschränkten Benutzer, sofern konfiguriert."""
        if self.db_app_user:
            return self._url(self.db_app_user, self.db_app_password)
        return self.owner_database_url

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
