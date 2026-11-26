#!/bin/sh
# Container-Start: Schema-Migrationen und Rechtevergabe (mit dem Hauptbenutzer),
# danach der eigentliche Prozess (CMD) mit dem eingeschränkten Anwendungsbenutzer.
set -e

echo "[entrypoint] Datenbankmigrationen (alembic upgrade head)"
alembic upgrade head

python -m app.dbsetup

echo "[entrypoint] Starte: $*"
exec "$@"
