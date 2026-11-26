#!/usr/bin/env bash
# =============================================================================
# Baut das Teams-App-Paket (ZIP) für Lagerfuchs.
#
#   bash scripts/build-teams-package.sh lagerfuchs.example.org "Abteilung XY"
#
# Ergebnis: deploy/teams/lagerfuchs-teams.zip (manifest.json, color.png, outline.png)
# Das Paket wird im Teams Admin Center bzw. über "Apps → App hochladen" eingespielt.
# =============================================================================
set -euo pipefail

FQDN="${1:?Aufruf: build-teams-package.sh <fqdn> [entwickler/abteilung]}"
DEVELOPER="${2:-Lagerfuchs Betrieb}"
cd "$(dirname "$0")/../deploy/teams"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

sed -e "s|__FQDN__|${FQDN}|g" -e "s|__DEVELOPER__|${DEVELOPER}|g" manifest.json > "$WORK/manifest.json"
cp color.png outline.png "$WORK/"

rm -f lagerfuchs-teams.zip
# python3 ist auf Ubuntu Server vorhanden; "zip" nicht unbedingt
( cd "$WORK" && python3 -m zipfile -c "$OLDPWD/lagerfuchs-teams.zip" manifest.json color.png outline.png )

echo "Teams-Paket erstellt: deploy/teams/lagerfuchs-teams.zip (für https://${FQDN})"
