"""Anmeldung, Sitzungen, Rollen, CSRF – mit Attrappen für AD und Entra."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.api.deps import SESSION_COOKIE, get_effective_settings, get_entra_client
from app.application.auth import resolve_entra_role, resolve_role
from app.core.config import get_settings
from app.domain.entities import EntraIdentity
from app.domain.enums import Role
from app.infrastructure.db.models import UserSession
from app.main import app
from tests.conftest import GROUPS, PASSWORD, login_as, make_client

# --- Rollenermittlung ------------------------------------------------------------


def test_resolve_role_highest_wins_and_ignores_case():
    settings = get_settings()
    assert resolve_role(["CN=Lagerfuchs-Leser, OU=Groups, DC=lab, DC=local"], settings) == Role.READER
    assert resolve_role(["cn=lagerfuchs-leser," + GROUPS, "cn=lagerfuchs-admins," + GROUPS], settings) == Role.ADMIN
    assert resolve_role(["cn=other," + GROUPS], settings) is None


def test_resolve_entra_role_from_app_roles_and_groups():
    settings = get_settings().model_copy(update={"entra_group_manager": "1111-AAAA"})
    assert (
        resolve_entra_role(EntraIdentity("a@x", "A", None, roles=["Lagerfuchs.Reader", "lagerfuchs.admin"]), settings)
        == Role.ADMIN
    )
    assert resolve_entra_role(EntraIdentity("b@x", "B", None, group_ids=["1111-aaaa"]), settings) == Role.MANAGER
    assert resolve_entra_role(EntraIdentity("c@x", "C", None, roles=["Something.Else"]), settings) is None


# --- Anmeldung und Cookie ----------------------------------------------------------


def test_login_sets_httponly_cookie_and_never_returns_the_token(anonymous: TestClient):
    response = anonymous.post("/api/v1/auth/login", json={"username": "admin", "password": PASSWORD})
    assert response.status_code == 200
    user = response.json()["user"]
    assert (user["username"], user["role"], user["access"]["global_admin"]) == ("admin", "admin", True)
    assert "token" not in response.text.lower()
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(SESSION_COOKIE + "=")
    for attribute in ("HttpOnly", "Secure", "SameSite=Lax", "Path=/"):
        assert attribute in cookie
    assert anonymous.get("/api/v1/auth/me").json()["role"] == "admin"


def test_login_wrong_password_and_missing_group(anonymous: TestClient):
    assert anonymous.post("/api/v1/auth/login", json={"username": "admin", "password": "falsch"}).status_code == 401
    assert anonymous.post("/api/v1/auth/login", json={"username": "gast", "password": PASSWORD}).status_code == 403


def test_protected_endpoint_requires_session(anonymous: TestClient):
    assert anonymous.get("/api/v1/articles").status_code == 401


def test_reader_must_not_write(reader: TestClient):
    response = reader.post("/api/v1/articles", json={"article_number": "X-1", "name": "Test", "category_id": 1})
    assert response.status_code == 403


# --- CSRF ----------------------------------------------------------------------------


def test_writes_without_csrf_header_are_rejected(manager: TestClient):
    """Eine fremde Webseite kann das Cookie mitschicken lassen, aber nicht den eigenen Header."""
    cookies = dict(manager.cookies)
    foreign = TestClient(app, base_url="https://testserver", cookies=cookies)  # ohne X-Requested-With
    assert foreign.get("/api/v1/auth/me").status_code == 200  # Lesen geht
    blocked = foreign.post("/api/v1/manufacturers", json={"name": "CSRF GmbH"})
    assert blocked.status_code == 403 and "CSRF" in blocked.json()["detail"]
    assert foreign.post("/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}).status_code == 403


# --- Abmelden, Widerruf, Ablauf, Rollenentzug -----------------------------------------


def test_logout_invalidates_the_session_on_the_server(manager: TestClient):
    stolen = dict(manager.cookies)
    assert manager.post("/api/v1/auth/logout").status_code == 204
    # Selbst mit dem alten Cookie-Wert kommt man nicht mehr hinein
    thief = TestClient(app, base_url="https://testserver", cookies=stolen)
    assert thief.get("/api/v1/auth/me").status_code == 401


def test_admin_can_list_and_revoke_sessions(admin: TestClient, manager: TestClient, reader: TestClient):
    assert reader.get("/api/v1/sessions").status_code == 403
    active = admin.get("/api/v1/sessions").json()
    assert any(s["current"] and s["username"] == "admin" for s in active)
    target = next(s for s in active if s["username"] == "lager")
    assert admin.delete(f"/api/v1/sessions/{target['id']}").status_code == 204
    assert manager.get("/api/v1/auth/me").status_code == 401
    assert admin.delete(f"/api/v1/sessions/{target['id']}").status_code == 404


def _age_session(db, username: str, **values) -> None:
    newest = db.scalar(select(UserSession.id).where(UserSession.username == username).order_by(UserSession.id.desc()))
    db.execute(update(UserSession).where(UserSession.id == newest).values(**values))
    db.commit()


def test_session_ends_after_inactivity(reader: TestClient, db):
    _age_session(db, "leser", last_seen_at=datetime.now(UTC) - timedelta(hours=3))
    assert reader.get("/api/v1/auth/me").status_code == 401


def test_session_ends_after_maximum_lifetime(reader: TestClient, db):
    _age_session(db, "leser", expires_at=datetime.now(UTC) - timedelta(seconds=1))
    assert reader.get("/api/v1/auth/me").status_code == 401


def test_role_removed_in_directory_ends_session_at_next_recheck(manager: TestClient, db, fake_directory):
    fake_directory.users["lager"] = []  # aus der AD-Gruppe entfernt
    assert manager.get("/api/v1/auth/me").status_code == 200  # Prüfung ist noch nicht fällig
    _age_session(db, "lager", role_checked_at=datetime.now(UTC) - timedelta(minutes=20))
    assert manager.get("/api/v1/auth/me").status_code == 401


def test_role_change_in_directory_is_picked_up(manager: TestClient, db, fake_directory):
    fake_directory.users["lager"] = ["cn=lagerfuchs-leser," + GROUPS]  # herabgestuft
    _age_session(db, "lager", role_checked_at=datetime.now(UTC) - timedelta(minutes=20))
    assert manager.get("/api/v1/auth/me").json()["role"] == "reader"
    assert manager.post("/api/v1/manufacturers", json={"name": "Darf nicht"}).status_code == 403


# --- Microsoft Entra ID -----------------------------------------------------------------


def test_auth_config_reports_active_methods(anonymous: TestClient):
    assert anonymous.get("/api/v1/auth/config").json() == {"ldap": True, "entra": False, "local": False, "notice": ""}
    assert anonymous.get("/api/v1/auth/entra/login", follow_redirects=False).status_code == 404


def test_entra_flow_with_fake_identity_provider():
    """Kompletter Ablauf Login → Callback mit einer Attrappe statt Microsoft."""
    entra_settings = get_settings().model_copy(
        update={"auth_mode": "both", "entra_tenant_id": "t", "entra_client_id": "c", "entra_client_secret": "s"}
    )

    class FakeEntra:
        seen: dict = {}

        def authorization_url(self, *, state, nonce, code_challenge):
            FakeEntra.seen = {"state": state, "nonce": nonce}
            return f"https://login.example/authorize?state={state}"

        def redeem(self, *, code, code_verifier, nonce):
            assert nonce == FakeEntra.seen["nonce"] and len(code_verifier) > 40
            roles = ["Lagerfuchs.Manager"] if code == "good" else []
            return EntraIdentity("lager@example.org", "Lars", None, roles=roles)

    app.dependency_overrides[get_effective_settings] = lambda: entra_settings
    app.dependency_overrides[get_entra_client] = lambda: FakeEntra()
    try:
        browser = make_client()

        def start() -> str:
            response = browser.get("/api/v1/auth/entra/login", follow_redirects=False)
            assert response.status_code == 302 and "lagerfuchs_oidc" in response.headers["set-cookie"]
            return FakeEntra.seen["state"]

        start()
        wrong = browser.get("/api/v1/auth/entra/callback?code=good&state=falsch", follow_redirects=False)
        assert wrong.headers["location"].startswith("/#login_error=")

        state = start()
        no_role = browser.get(f"/api/v1/auth/entra/callback?code=norole&state={state}", follow_redirects=False)
        assert no_role.headers["location"].startswith("/#login_error=")
        assert browser.get("/api/v1/auth/me").status_code == 401

        state = start()
        ok = browser.get(f"/api/v1/auth/entra/callback?code=good&state={state}", follow_redirects=False)
        assert ok.headers["location"] == "/#login=ok"  # kein Token in der Adresse
        assert SESSION_COOKIE in ok.headers["set-cookie"]
        me = browser.get("/api/v1/auth/me").json()
        assert me["role"] == "manager" and me["username"] == "lager@example.org"
    finally:
        app.dependency_overrides.pop(get_effective_settings, None)
        app.dependency_overrides.pop(get_entra_client, None)


def test_two_browsers_have_independent_sessions():
    first, second = login_as("leser"), login_as("leser")
    first.post("/api/v1/auth/logout")
    assert first.get("/api/v1/auth/me").status_code == 401
    assert second.get("/api/v1/auth/me").status_code == 200


def test_entra_login_prompt_is_configurable():
    """Hinter dem Anwendungsproxy soll die bestehende Microsoft-Sitzung still weiterverwendet werden."""
    from app.infrastructure.entra.client import EntraClient

    base = get_settings().model_copy(
        update={"entra_tenant_id": "t", "entra_client_id": "c", "server_name": "lagerfuchs.example.org"}
    )
    url = EntraClient(base).authorization_url(state="s", nonce="n", code_challenge="x")
    assert "prompt=select_account" in url
    assert "redirect_uri=https%3A%2F%2Flagerfuchs.example.org%2Fapi%2Fv1%2Fauth%2Fentra%2Fcallback" in url
    silent = EntraClient(base.model_copy(update={"entra_login_prompt": ""})).authorization_url(
        state="s", nonce="n", code_challenge="x"
    )
    assert "prompt=" not in silent
