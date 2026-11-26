#!/usr/bin/env bash
# =============================================================================
# Lagerfuchs – Backup von Datenbank und Konfiguration
#
#   sudo bash scripts/backup.sh
#
# Erzeugt in BACKUP_DIR (Standard: /var/backups/lagerfuchs):
#   lagerfuchs-db-<zeit>.dump         PostgreSQL-Dump (Custom-Format, konsistent, im laufenden Betrieb)
#   lagerfuchs-config-<zeit>.tar.gz   .env und Zertifikate (enthält Geheimnisse!)
#   *.sha256                        Prüfsummen
# Ältere Sicherungen als RETENTION_DAYS (Standard: 14) werden gelöscht.
# Das Zielverzeichnis sollte zusätzlich extern gesichert werden (NAS, Backup-Software).
# =============================================================================
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/var/backups/lagerfuchs}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
cd "$(dirname "$0")/.."

STAMP="$(date +%Y%m%d-%H%M%S)"
DB_FILE="$BACKUP_DIR/lagerfuchs-db-$STAMP.dump"
CFG_FILE="$BACKUP_DIR/lagerfuchs-config-$STAMP.tar.gz"

umask 077
mkdir -p "$BACKUP_DIR"

echo "[backup] Datenbank → $DB_FILE"
# Zugangsdaten stammen aus der Umgebung des Datenbank-Containers
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$DB_FILE.tmp"
mv "$DB_FILE.tmp" "$DB_FILE"

# Lesbarkeit des Dumps prüfen
docker compose exec -T db pg_restore --list < "$DB_FILE" > /dev/null

echo "[backup] Konfiguration → $CFG_FILE"
tar czf "$CFG_FILE" .env certs

( cd "$BACKUP_DIR" && sha256sum "$(basename "$DB_FILE")" "$(basename "$CFG_FILE")" > "lagerfuchs-$STAMP.sha256" )

echo "[backup] Sicherungen älter als $RETENTION_DAYS Tage entfernen"
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'lagerfuchs-*' -mtime +"$RETENTION_DAYS" -delete

echo "[backup] Fertig: $(du -h "$DB_FILE" | cut -f1) Datenbank-Dump"
