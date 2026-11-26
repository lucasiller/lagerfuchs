#!/bin/sh
# Wird beim Start des Proxy-Containers ausgeführt (siehe compose.yaml).
#
# Steht Lagerfuchs hinter einem vorgeschalteten Proxy – z. B. dem Connector des
# Microsoft-Entra-Anwendungsproxys –, kommen alle Anfragen von dessen Adresse. Damit das
# Anmelde-Limit je Benutzer zählt und im Log die echte Adresse steht, übernimmt Nginx die
# Client-Adresse aus dem Header X-Forwarded-For – aber nur von den hier genannten Systemen.
#
# TRUSTED_PROXIES: Adressen oder Netze (CIDR), durch Komma oder Leerzeichen getrennt.
# Leer = niemandem vertrauen (Standard): Der Header wird ignoriert.
set -eu

TARGET=/etc/nginx/conf.d/00-realip.conf
: > "$TARGET"

for entry in $(printf '%s' "${TRUSTED_PROXIES:-}" | tr ',' ' '); do
  # Nur Adressen und Netze zulassen – nichts, was die Konfiguration verändern könnte
  case "$entry" in
    *[!0-9a-fA-F.:/]*) echo "[realip] Ungültiger Eintrag in TRUSTED_PROXIES übersprungen: $entry" >&2; continue ;;
  esac
  echo "set_real_ip_from $entry;" >> "$TARGET"
done

if [ -s "$TARGET" ]; then
  {
    echo "real_ip_header X-Forwarded-For;"
    echo "real_ip_recursive on;"
  } >> "$TARGET"
  echo "[realip] Client-Adresse wird übernommen von: ${TRUSTED_PROXIES}"
fi
