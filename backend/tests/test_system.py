"""Systemkonfiguration aus der Weboberfläche: Speichern, Verschlüsseln, Testen, Zurücksetzen."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.application import sysconfig
from app.core.config import get_settings
from tests.conftest import GROUPS


class ReachableLdap:
    """Attrappe eines erreichbaren Verzeichnisdienstes für die Verbindungstests."""

    def __init__(self, settings):
        self.settings = settings

    def check(self):
        return {"users": 3, "groups": 3}

    def lookup_groups(self, username):
        return ["cn=lagerfuchs-admins," + GROUPS] if username == "admin" else None

    def authenticate(self, username, password):
        return None


@pytest.fixture(autouse=True)
def clean_config(admin: TestClient):
    """Jeder Test beginnt und endet ohne gespeicherte Konfiguration."""
    admin.delete("/api/v1/system/config")
    yield
    sysconfig.invalidate_cache()
    admin.delete("/api/v1/system/config")


def _save(client: TestClient, values: dict, force: bool = False) -> dict:
    response = client.put("/api/v1/system/config", json={"values": values, "force": force})
    assert response.status_code == 200, response.text
    return response.json()


def test_config_is_admin_only_and_hides_secrets(admin: TestClient, manager: TestClient):
    assert manager.get("/api/v1/system/config").status_code == 403
    assert manager.put("/api/v1/system/config", json={"values": {"login_notice": "x"}}).status_code == 403
    config = admin.get("/api/v1/system/config").json()
    assert config["from_ui"] == [] and config["locked"] is False
    assert config["values"]["ldap_bind_password"] is True  # gesetzt – aber nie der Wert
    assert "unused" not in admin.get("/api/v1/system/config").text
    assert config["values"]["ldap_uri"] == "ldap://ldap.invalid:389"


def test_session_settings_and_login_notice_apply_without_restart(admin: TestClient, anonymous: TestClient):
    result = _save(admin, {"session_idle_minutes": 45, "login_notice": "  Nur für den Dienstgebrauch  "})
    assert result["saved"] is True and result["checks"] == []  # Anmeldung unverändert → kein Verbindungstest
    assert result["config"]["from_ui"] == ["login_notice", "session_idle_minutes"]
    assert result["config"]["values"]["session_idle_minutes"] == 45
    assert anonymous.get("/api/v1/auth/config").json()["notice"] == "Nur für den Dienstgebrauch"
    entry = admin.get("/api/v1/audit", params={"entity_type": "system_config"}).json()["items"][0]
    assert entry["changes"]["session_idle_minutes"] == {"old": 120, "new": 45}


def test_unreachable_directory_is_not_saved_unless_forced(admin: TestClient):
    """Schutz vor dem Aussperren: Eine Anmeldekonfiguration, die nicht funktioniert, wird nicht übernommen."""
    result = _save(admin, {"ldap_uri": "ldap://gibt-es-nicht.invalid:389"})
    assert result["saved"] is False
    assert result["checks"][0]["ok"] is False and "Dienstkonto" in result["checks"][0]["name"]
    assert admin.get("/api/v1/system/config").json()["values"]["ldap_uri"] == "ldap://ldap.invalid:389"

    forced = _save(admin, {"ldap_uri": "ldap://gibt-es-nicht.invalid:389"}, force=True)
    assert forced["saved"] is True and forced["config"]["values"]["ldap_uri"] == "ldap://gibt-es-nicht.invalid:389"


def test_secrets_are_stored_encrypted_and_never_returned(admin: TestClient, db, monkeypatch):
    monkeypatch.setattr(sysconfig, "LdapDirectory", ReachableLdap)
    result = _save(admin, {"ldap_bind_password": "Geheim-4711!", "ldap_bind_dn": "cn=neu,dc=lab,dc=local"})
    assert result["saved"] is True and all(c["ok"] for c in result["checks"])
    assert result["config"]["values"]["ldap_bind_password"] is True

    raw = db.execute(text("SELECT value::text FROM app_settings WHERE key = 'system_config'")).scalar_one()
    assert "Geheim-4711!" not in raw and "cn=neu,dc=lab,dc=local" in raw
    assert sysconfig.effective(db).ldap_bind_password == "Geheim-4711!"  # die Anwendung kann es lesen

    # Leeres Passwort beim nächsten Speichern = unverändert lassen
    _save(admin, {"ldap_bind_password": "", "ldap_attr_mail": "userPrincipalName"})
    sysconfig.invalidate_cache()
    assert sysconfig.effective(db).ldap_bind_password == "Geheim-4711!"
    audit = admin.get("/api/v1/audit", params={"entity_type": "system_config", "page_size": 5}).text
    assert "Geheim-4711!" not in audit and "geändert" in audit


def test_connection_test_reports_role_without_saving(admin: TestClient, monkeypatch):
    monkeypatch.setattr(sysconfig, "LdapDirectory", ReachableLdap)
    checks = admin.post(
        "/api/v1/system/config/test", json={"values": {"ldap_uri": "ldaps://dc.example:636"}, "username": "admin"}
    ).json()
    by_name = {c["name"]: c for c in checks}
    assert by_name["LDAP: Verbindung und Dienstkonto"]["detail"] == "ldaps://dc.example:636"
    assert by_name["LDAP: Rolle von admin"]["ok"] and by_name["LDAP: Rolle von admin"]["detail"] == "Administrator"
    assert admin.get("/api/v1/system/config").json()["from_ui"] == []  # nichts gespeichert


def test_entra_configuration_is_validated_and_checked(admin: TestClient, monkeypatch):
    # formale Prüfung: Entra ohne Mandant ist unzulässig
    incomplete = admin.put("/api/v1/system/config", json={"values": {"auth_mode": "entra"}})
    assert incomplete.status_code == 422 and "ENTRA_TENANT_ID" in incomplete.json()["detail"]
    assert admin.put("/api/v1/system/config", json={"values": {"postgres_password": "x"}}).status_code == 422

    monkeypatch.setattr(sysconfig, "LdapDirectory", ReachableLdap)
    monkeypatch.setattr(
        sysconfig,
        "check_entra",
        lambda s: [
            ("Mandant gefunden", True, s.entra_tenant_id),
            ("Anwendung und Schlüssel gültig", False, "Der geheime Clientschlüssel ist falsch"),
        ],
    )
    values = {"auth_mode": "both", "entra_tenant_id": "t-1", "entra_client_id": "c-1", "entra_client_secret": "falsch"}
    rejected = _save(admin, values)
    assert rejected["saved"] is False and any("schlüssel" in c["detail"].lower() for c in rejected["checks"])

    monkeypatch.setattr(sysconfig, "check_entra", lambda s: [("Mandant gefunden", True, s.entra_tenant_id)])
    accepted = _save(admin, values)
    assert accepted["saved"] is True and accepted["config"]["values"]["auth_mode"] == "both"
    assert accepted["config"]["callback_url"].endswith("/api/v1/auth/entra/callback")
    assert admin.get("/api/v1/auth/config").json()["entra"] is True


def test_reset_and_emergency_lock(admin: TestClient, anonymous: TestClient, db, monkeypatch):
    _save(admin, {"login_notice": "Hinweis"})
    assert admin.delete("/api/v1/system/config").status_code == 204
    assert anonymous.get("/api/v1/auth/config").json()["notice"] == ""

    _save(admin, {"login_notice": "Hinweis"})
    locked = get_settings().model_copy(update={"system_config_locked": True})
    monkeypatch.setattr(sysconfig, "get_settings", lambda: locked)
    sysconfig.invalidate_cache()
    assert sysconfig.effective(db).login_notice == ""  # Werte aus der Oberfläche werden ignoriert
    blocked = admin.put("/api/v1/system/config", json={"values": {"login_notice": "x"}})
    assert blocked.status_code == 422 and "gesperrt" in blocked.json()["detail"]
    assert admin.get("/api/v1/system/config").json()["locked"] is True


def test_system_status(admin: TestClient, reader: TestClient):
    assert reader.get("/api/v1/system/status").status_code == 403
    status = admin.get("/api/v1/system/status").json()
    assert status["database"]["schema"] == "0003" and status["database"]["size_mb"] > 0
    assert status["counts"]["active_sessions"] >= 1 and status["auth"]["ldap"] is True
    assert status["certificate"] is None or "days_left" in status["certificate"]


# --- Lokaler Administrator ---------------------------------------------------------------

LOCAL_PASSWORD = "Notfall-Zugang-2026!"


@pytest.fixture
def local_admin(admin: TestClient):
    """Richtet den lokalen Administrator ein und entfernt ihn nach dem Test wieder."""
    response = admin.put("/api/v1/system/local-admin", json={"username": "Root.Lokal", "password": LOCAL_PASSWORD})
    assert response.status_code == 200, response.text
    yield response.json()
    admin.delete("/api/v1/system/local-admin")


def _local_login(password: str = LOCAL_PASSWORD, username: str = "root.lokal"):
    from tests.conftest import make_client

    client = make_client()
    return client, client.post("/api/v1/auth/login", json={"username": username, "password": password})


def test_local_admin_is_off_until_a_password_is_set(admin: TestClient, anonymous: TestClient):
    assert anonymous.get("/api/v1/auth/config").json()["local"] is False
    assert admin.get("/api/v1/system/local-admin").json()["enabled"] is False
    _client, response = _local_login()
    assert response.status_code == 401  # kein lokales Konto → normale Ablehnung


def test_local_admin_has_full_rights_and_is_audited(admin: TestClient, anonymous: TestClient, local_admin, db):
    assert local_admin["enabled"] is True and local_admin["username"] == "root.lokal"
    assert anonymous.get("/api/v1/auth/config").json()["local"] is True
    raw = db.execute(text("SELECT value::text FROM app_settings WHERE key = 'local_admin'")).scalar_one()
    assert LOCAL_PASSWORD not in raw and "scrypt$" in raw  # nur der Hash

    client, response = _local_login(username="ROOT.lokal")
    assert response.status_code == 200
    user = response.json()["user"]
    assert (user["username"], user["role"], user["access"]["global_admin"]) == ("root.lokal", "admin", True)
    # darf alles, was Administratoren dürfen
    assert client.get("/api/v1/system/config").status_code == 200
    assert client.get("/api/v1/access/rules").status_code == 200
    session = next(s for s in client.get("/api/v1/sessions").json() if s["current"])
    assert session["auth_via"] == "local"
    # Die Nutzung des Notfallkontos steht im Audit-Trail
    entries = admin.get("/api/v1/audit", params={"entity_type": "local_admin"}).json()["items"]
    assert [e["action"] for e in entries[:2]] == ["login", "create"] and entries[0]["username"] == "root.lokal"


def test_local_admin_password_rules_and_permissions(admin: TestClient, manager: TestClient):
    for weak in ("kurz", "aaaaaaaaaaaaaaaaaa"):
        assert admin.put("/api/v1/system/local-admin", json={"username": "admin", "password": weak}).status_code == 422
    assert (
        admin.put("/api/v1/system/local-admin", json={"username": "a b", "password": LOCAL_PASSWORD}).status_code == 422
    )
    assert (
        manager.put("/api/v1/system/local-admin", json={"username": "admin", "password": LOCAL_PASSWORD}).status_code
        == 403
    )
    assert manager.get("/api/v1/system/local-admin").status_code == 403


def test_local_admin_locks_after_failed_attempts(admin: TestClient, local_admin):
    for _ in range(5):
        assert _local_login("falsches-passwort")[1].status_code == 401
    _client, locked = _local_login()  # jetzt auch mit richtigem Passwort gesperrt
    assert locked.status_code == 401 and "gesperrt" in locked.json()["detail"]
    assert admin.get("/api/v1/system/local-admin").json()["locked_until"] is not None
    # Ein Administrator hebt die Sperre auf, indem er das Passwort neu setzt
    admin.put("/api/v1/system/local-admin", json={"username": "root.lokal", "password": LOCAL_PASSWORD})
    assert _local_login()[1].status_code == 200


def test_local_admin_can_be_limited_to_networks_and_disabled(admin: TestClient, local_admin):
    _save(admin, {"local_admin_networks": "10.1.0.0/16, 192.168.0.0/24"})
    _client, outside = _local_login()  # der Testclient kommt nicht aus diesen Netzen
    assert outside.status_code == 403 and "nicht erlaubt" in outside.json()["detail"]
    _save(admin, {"local_admin_networks": ""})
    client, inside = _local_login()
    assert inside.status_code == 200

    assert admin.delete("/api/v1/system/local-admin").status_code == 204
    assert _local_login()[1].status_code == 401
    # Bestehende Sitzung des lokalen Kontos bleibt bis zu ihrem Ende gültig; ein Administrator kann sie widerrufen
    assert client.get("/api/v1/auth/me").status_code == 200


def test_directory_users_are_unaffected_by_the_local_account(local_admin):
    from tests.conftest import login_as

    assert login_as("lager").get("/api/v1/auth/me").json()["role"] == "manager"


# --- Nur lokaler Administrator (Ersteinrichtung) ----------------------------------------


def test_local_mode_starts_in_production_without_directory_values():
    from app.core.config import Settings

    settings = Settings(
        _env_file=None,
        app_env="production",
        auth_mode="local",
        jwt_secret="x" * 40,
        postgres_password="p",
        db_app_user="app",
        db_app_password="a",
        ldap_uri="",
        ldap_bind_dn="",
        ldap_bind_password="",
        entra_tenant_id="",
    )
    assert settings.ldap_enabled is False and settings.entra_enabled is False


def test_local_mode_needs_a_local_admin(admin: TestClient):
    response = admin.put("/api/v1/system/config", json={"values": {"auth_mode": "local"}})
    assert response.status_code == 422 and "lokalen Administrator" in response.text


def test_local_mode_allows_only_the_local_admin(admin: TestClient, anonymous: TestClient, local_admin):
    from tests.conftest import PASSWORD, make_client

    result = _save(admin, {"auth_mode": "local"})
    assert result["saved"] is True and result["checks"] == []
    assert anonymous.get("/api/v1/auth/config").json() | {"notice": None} == {
        "ldap": False,
        "entra": False,
        "local": True,
        "notice": None,
    }
    # Verzeichniskonten kommen nicht mehr herein – mit derselben Meldung wie bei falschem Passwort
    rejected = make_client().post("/api/v1/auth/login", json={"username": "admin", "password": PASSWORD})
    assert rejected.status_code == 401
    _client, accepted = _local_login()
    assert accepted.status_code == 200
    assert admin.get("/api/v1/system/status").json()["auth"]["mode"] == "local"
