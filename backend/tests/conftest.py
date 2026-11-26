"""Testumgebung: eigene PostgreSQL-Testdatenbank, Attrappen für AD und Entra.

    docker compose exec backend pytest

Die Tests laufen gegen eine echte Datenbank (Sperren, Trigger und Rechte lassen sich nur dort
prüfen). Sie wird bei jedem Lauf neu angelegt: <POSTGRES_DB>_test auf demselben Server.
Umgebungsvariablen werden gesetzt, BEVOR die App importiert wird.
"""

import os

TEST_ENV = {
    "APP_ENV": "development",
    "AUTH_MODE": "ldap",
    "JWT_SECRET": "test-secret-test-secret-test-secret-1234",
    "POSTGRES_DB": os.environ.get("POSTGRES_DB", "lagerfuchs") + "_test",
    # Tests verbinden sich als Hauptbenutzer; die Rechte des Anwendungsbenutzers prüft test_security.py gezielt
    "DB_APP_USER": "",
    "DB_APP_PASSWORD": "",
    "SESSION_RECHECK_MINUTES": "15",
    "LDAP_URI": "ldap://ldap.invalid:389",
    "LDAP_BIND_DN": "cn=svc,dc=lab,dc=local",
    "LDAP_BIND_PASSWORD": "unused",
    "LDAP_USER_BASE_DN": "ou=users,dc=lab,dc=local",
    "LDAP_GROUP_BASE_DN": "ou=groups,dc=lab,dc=local",
    "LDAP_GROUP_ADMIN": "CN=Lagerfuchs-Admins,OU=Groups,DC=lab,DC=local",
    "LDAP_GROUP_MANAGER": "CN=Lagerfuchs-Lagerverwalter,OU=Groups,DC=lab,DC=local",
    "LDAP_GROUP_READER": "CN=Lagerfuchs-Leser,OU=Groups,DC=lab,DC=local",
}
os.environ.update(TEST_ENV)

import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from alembic import command  # noqa: E402
from app.api.deps import get_directory  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.domain.entities import DirectoryUser  # noqa: E402
from app.infrastructure.db.session import get_sessionmaker  # noqa: E402
from app.main import app  # noqa: E402

GROUPS = "ou=groups,dc=lab,dc=local"
PASSWORD = "richtig"
CSRF = {"X-Requested-With": "Lagerfuchs"}


class FakeDirectory:
    """Ersetzt das Active Directory. Gruppen lassen sich im Test ändern (Rollenentzug)."""

    users: dict[str, list[str]] = {}

    @classmethod
    def reset(cls) -> None:
        cls.users = {
            "admin": ["cn=lagerfuchs-admins," + GROUPS, "cn=lagerfuchs-leser," + GROUPS],
            "lager": ["cn=lagerfuchs-lagerverwalter," + GROUPS],
            "leser": ["cn=lagerfuchs-leser," + GROUPS],
            "gast": ["cn=irgendwas," + GROUPS],
        }

    def authenticate(self, username: str, password: str) -> DirectoryUser | None:
        if username not in self.users or password != PASSWORD:
            return None
        return DirectoryUser(
            username=username,
            dn=f"uid={username},ou=users,dc=lab,dc=local",
            display_name=username.title(),
            email=None,
            group_dns=self.users[username],
        )

    def lookup_groups(self, username: str) -> list[str] | None:
        return self.users.get(username)


@pytest.fixture(scope="session", autouse=True)
def database():
    """Legt die Testdatenbank frisch an und spielt alle Migrationen ein."""
    settings = get_settings()
    admin_url = settings.owner_database_url.set(database="postgres")
    engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{settings.postgres_db}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{settings.postgres_db}"'))
    engine.dispose()
    command.upgrade(Config("alembic.ini"), "head")
    yield


@pytest.fixture(autouse=True)
def fake_directory():
    FakeDirectory.reset()
    app.dependency_overrides[get_directory] = lambda: FakeDirectory()
    yield FakeDirectory
    app.dependency_overrides.pop(get_directory, None)


def make_client() -> TestClient:
    # https, damit der Client das Secure-Cookie zurücksendet; CSRF-Header wie das Frontend
    return TestClient(app, base_url="https://testserver", headers=CSRF)


def login_as(username: str) -> TestClient:
    client = make_client()
    response = client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return client


@pytest.fixture
def anonymous() -> TestClient:
    return make_client()


@pytest.fixture
def admin() -> TestClient:
    return login_as("admin")


@pytest.fixture
def manager() -> TestClient:
    return login_as("lager")


@pytest.fixture
def reader() -> TestClient:
    return login_as("leser")


@pytest.fixture
def db():
    with get_sessionmaker()() as session:
        yield session


_counter = iter(range(1, 1_000_000))


@pytest.fixture
def stockroom(manager: TestClient) -> dict:
    """Ein Standort mit zwei Lagerorten und ein Artikel mit 10 Stück am ersten Lagerort."""
    n = next(_counter)
    boss = login_as("admin")  # Standorte und Lagerorte legt ein Administrator an
    site = boss.post("/api/v1/sites", json={"code": f"T{n}", "name": f"Teststandort {n}"}).json()
    loc_a = boss.post("/api/v1/storage-locations", json={"site_id": site["id"], "name": "Schrank A"}).json()
    loc_b = boss.post("/api/v1/storage-locations", json={"site_id": site["id"], "name": "Schrank B"}).json()
    category = manager.get("/api/v1/categories").json()[0]
    article = manager.post(
        "/api/v1/articles",
        json={
            "article_number": f"TEST-{n:05d}",
            "name": f"Testartikel {n}",
            "category_id": category["id"],
            "min_stock": 5,
            "initial_stock": 10,
            "storage_location_id": loc_a["id"],
        },
    )
    assert article.status_code == 201, article.text
    return {"site": site, "a": loc_a, "b": loc_b, "article": article.json(), "category": category}
