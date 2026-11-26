#!/usr/bin/env bash
# =============================================================================
# Bildschirmfotos für die Dokumentation neu erzeugen (docs/bilder/).
#
#   bash scripts/screenshots/run.sh
#
# Voraussetzung: die ENTWICKLUNGSUMGEBUNG läuft (compose.dev.yaml) mit Demodaten
# (python -m app.seed) und den Testbenutzern aus dev/ldap/bootstrap.ldif.
# Ein Playwright-Container klickt die Anwendung über den Reverse Proxy durch.
# Nicht gegen die Produktion ausführen – die Bilder zeigen dann echte Daten.
# =============================================================================
set -euo pipefail
cd "$(dirname "$0")/../.."

PLAYWRIGHT_VERSION=1.49.1
# Netz des Reverse Proxys dieses Projekts (auf dem Host können weitere Compose-Projekte laufen)
NETWORK="$(docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{println $k}}{{end}}' "$(docker compose ps -q proxy)" | grep -m1 '_frontend$')"
PASSWORD="$(grep -m1 '^userPassword:' dev/ldap/bootstrap.ldif | cut -d' ' -f2-)"

mkdir -p docs/bilder
docker run --rm --network "$NETWORK" --ipc=host \
  -e DEMO_PASSWORD="$PASSWORD" -e BASE_URL=https://proxy -e OUT_DIR=/out \
  -v "$PWD/scripts/screenshots:/work:ro" -v "$PWD/docs/bilder:/out" \
  "mcr.microsoft.com/playwright:v${PLAYWRIGHT_VERSION}-noble" \
  bash -c "mkdir /run-dir && cd /run-dir && cp /work/screenshots.mjs . && npm init -y >/dev/null && npm install --silent playwright@${PLAYWRIGHT_VERSION} >/dev/null 2>&1 && node screenshots.mjs"

ls -lh docs/bilder
