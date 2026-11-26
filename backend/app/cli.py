"""Betriebswerkzeuge.

docker compose exec backend python -m app.cli ldap-test <benutzername>
    Prüft Verbindung, Dienstkonto, Benutzersuche, Passwort und Rollenzuordnung
    (mit der wirksamen Konfiguration: .env plus Werte aus der Oberfläche).

docker compose exec backend python -m app.cli config-reset
    Notfall: verwirft alle Einstellungen aus der Weboberfläche – es gilt wieder die .env.
    Hilft, wenn eine falsche Anmeldekonfiguration alle ausgesperrt hat.
"""

import getpass
import sys

from app.application import localadmin, sysconfig
from app.application.auth import resolve_role
from app.domain.errors import DomainError
from app.infrastructure.db.session import get_sessionmaker
from app.infrastructure.ldap.client import LdapDirectory


def local_admin(username: str) -> int:
    password = getpass.getpass(f"Neues Passwort für den lokalen Administrator '{username}': ")
    if password != getpass.getpass("Passwort wiederholen: "):
        print("FEHLER: Die Eingaben stimmen nicht überein.")
        return 1
    try:
        with get_sessionmaker()() as db:
            localadmin.set_password(db, None, username=username, password=password)
    except DomainError as exc:
        print(f"FEHLER: {exc.message}")
        return 1
    print(f"Lokaler Administrator '{username}' ist eingerichtet.")
    return 0


def local_admin_disable() -> int:
    with get_sessionmaker()() as db:
        removed = localadmin.disable(db, None)
    print("Lokaler Administrator deaktiviert." if removed else "Es war kein lokaler Administrator eingerichtet.")
    return 0


def config_reset() -> int:
    with get_sessionmaker()() as db:
        removed = sysconfig.reset(db)
    print(
        "Einstellungen aus der Oberfläche verworfen – es gilt die .env."
        if removed
        else "Es waren keine Einstellungen aus der Oberfläche gespeichert."
    )
    print("Hinweis: Laufende Serverprozesse übernehmen das nach wenigen Sekunden.")
    return 0


def ldap_test(username: str) -> int:
    with get_sessionmaker()() as db:
        settings = sysconfig.effective(db)
    print(f"LDAP-Server:  {settings.ldap_uri}")
    print(f"Dienstkonto:  {settings.ldap_bind_dn}")
    password = getpass.getpass(f"Passwort für {username}: ")
    try:
        user = LdapDirectory(settings).authenticate(username, password)
    except DomainError as exc:
        print(f"FEHLER: {exc.message} (Details im Backend-Log)")
        return 2
    if user is None:
        print("FEHLER: Benutzer nicht gefunden oder Passwort falsch")
        return 1
    print(f"Benutzer-DN:  {user.dn}")
    print(f"Anzeigename:  {user.display_name}")
    print(f"E-Mail:       {user.email}")
    print("Gruppen:")
    for dn in user.group_dns:
        print(f"  - {dn}")
    role = resolve_role(user.group_dns, settings)
    print(f"Lagerfuchs-Rolle: {role.value if role else 'KEINE (Anmeldung würde abgelehnt)'}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "ldap-test":
        sys.exit(ldap_test(sys.argv[2]))
    if len(sys.argv) in (2, 3) and sys.argv[1] == "local-admin":
        sys.exit(local_admin(sys.argv[2] if len(sys.argv) == 3 else "admin"))
    if len(sys.argv) == 2 and sys.argv[1] == "local-admin-disable":
        sys.exit(local_admin_disable())
    if len(sys.argv) == 2 and sys.argv[1] == "config-reset":
        sys.exit(config_reset())
    print(__doc__)
    sys.exit(64)
