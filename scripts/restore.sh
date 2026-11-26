#!/usr/bin/env bash
# =============================================================================
# Lagerfuchs – Datenbank aus einem Dump wiederherstellen
#
#   sudo bash scripts/restore.sh /var/backups/lucasiller/lagerfuchs-db-<zeit>.dump
#
# ACHTUNG: Der aktuelle Datenbankinhalt wird durch den Dump ERSETZT.
# Wird auch für den Umzug auf einen neuen Server verwendet.
# =============================================================================
set -euo pipefail

DUMP="${1:?Aufruf: restore.sh <pfad-zum-dump>}"
if [[ ! -f "$DUMP" ]]; then
  echo "Datei nicht gefunden: $DUMP" >&2
  exit 1
fi
DUMP="$(readlink -f "$DUMP")"
cd "$(dirname "$0")/.."

if [[ "${FORCE:-}" != "yes" ]]; then
  read -r -p "Datenbank wirklich durch '$DUMP' ersetzen? (ja/nein) " answer
  [[ "$answer" == "ja" ]] || { echo "Abgebrochen."; exit 1; }
fi

echo "[restore] Datenbank starten, Anwendung anhalten"
docker compose up -d db
docker compose stop backend

echo "[restore] Warte auf PostgreSQL"
until docker compose exec -T db sh -c 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > /dev/null 2>&1; do
  sleep 2
done

echo "[restore] Dump einspielen"
docker compose exec -T db sh -c \
  'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --no-privileges --single-transaction' \
  < "$DUMP"

echo "[restore] Anwendung starten (führt ausstehende Schema-Migrationen automatisch aus)"
docker compose up -d

echo "[restore] Fertig. Status:"
docker compose ps
