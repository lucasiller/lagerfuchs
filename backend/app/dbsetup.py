"""Legt den eingeschränkten Datenbankbenutzer der Anwendung an und vergibt seine Rechte.

Wird beim Containerstart nach den Migrationen mit dem Hauptbenutzer ausgeführt
(siehe entrypoint.sh) und ist beliebig oft wiederholbar:

    python -m app.dbsetup

Die Anwendung selbst verbindet sich danach nur noch als DB_APP_USER. Dieser darf
Tabellen lesen und schreiben, aber weder das Schema ändern noch Einträge im
Audit-Trail oder in der Buchungshistorie ändern oder löschen.
"""

import re
import sys

from psycopg import sql
from sqlalchemy import create_engine, text

from app.core.config import get_settings

IMMUTABLE_TABLES = ("audit_log", "stock_movements")


def main() -> int:
    settings = get_settings()
    user = settings.db_app_user
    if not user:
        print("[dbsetup] DB_APP_USER nicht gesetzt – Anwendung nutzt den Hauptbenutzer (nur für Entwicklung).")
        return 0
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", user) or user == settings.postgres_user:
        print("[dbsetup] DB_APP_USER muss ein einfacher Name sein und sich von POSTGRES_USER unterscheiden.")
        return 1
    if not settings.db_app_password:
        print("[dbsetup] DB_APP_PASSWORD fehlt.")
        return 1

    role = sql.Identifier(user)
    database = sql.Identifier(settings.postgres_db)
    engine = create_engine(settings.owner_database_url)
    with engine.begin() as conn:
        raw = conn.connection.driver_connection
        exists = conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :name"), {"name": user})
        verb = sql.SQL("ALTER ROLE" if exists else "CREATE ROLE")
        statements = [
            sql.SQL("{} {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}").format(
                verb, role, sql.Literal(settings.db_app_password)
            ),
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(database, role),
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role),
            sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}").format(role),
            sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(role),
            # Schemaversion: nur lesen
            sql.SQL("REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM {}").format(role),
        ]
        for table in IMMUTABLE_TABLES:
            statements.append(
                sql.SQL("REVOKE UPDATE, DELETE, TRUNCATE ON {} FROM {}").format(sql.Identifier(table), role)
            )
        for statement in statements:
            conn.exec_driver_sql(statement.as_string(raw))
    engine.dispose()
    print(f"[dbsetup] Datenbankbenutzer '{user}' eingerichtet (ohne Änderungsrechte an {', '.join(IMMUTABLE_TABLES)}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
