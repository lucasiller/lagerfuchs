#!/usr/bin/env bash
# =============================================================================
# Erzeugt eine eigene kleine Zertifizierungsstelle (CA) und damit ein Serverzertifikat –
# für Test, Demo oder den Start, solange noch kein Zertifikat der eigenen PKI oder von
# Let's Encrypt vorliegt. install.sh ruft das Skript automatisch auf.
#
#   bash scripts/gen-cert.sh lagerfuchs.example.org [IP-Adresse]
#
# Ergebnis:
#   certs/selfsigned-ca/ca.crt  → auf den Geräten als vertrauenswürdige Stammzertifizierungsstelle
#                                 importieren, dann verschwindet die Zertifikatswarnung
#   certs/selfsigned-ca/ca.key  → privater Schlüssel der CA (bleibt auf dem Server)
#   certs/server/server.crt     → Zertifikat für den Reverse Proxy
#   certs/server/server.key     → privater Schlüssel des Reverse Proxys
#
# Eigenes Zertifikat stattdessen: Zertifikat samt Zwischenzertifikaten nach
# certs/server/server.crt, Schlüssel nach certs/server/server.key (siehe docs/03-installation-lagerfuchs.md).
# =============================================================================
set -euo pipefail

FQDN="${1:?Aufruf: gen-cert.sh <fqdn> [ip]}"
IP="${2:-}"
cd "$(dirname "$0")/.."
mkdir -p certs/selfsigned-ca certs/server

if [[ ! -f certs/selfsigned-ca/ca.key ]]; then
  openssl req -x509 -newkey rsa:4096 -nodes -days 3650 \
    -keyout certs/selfsigned-ca/ca.key -out certs/selfsigned-ca/ca.crt \
    -subj "/O=Lagerfuchs/CN=Lagerfuchs CA ${FQDN}" 2>/dev/null
fi

SAN="DNS:${FQDN}"
if [[ -n "$IP" ]]; then
  SAN="${SAN},IP:${IP}"
fi

openssl req -newkey rsa:2048 -nodes \
  -keyout certs/server/server.key -out certs/server/server.csr \
  -subj "/O=Lagerfuchs/CN=${FQDN}" 2>/dev/null

# 825 Tage: längere Laufzeiten lehnen Apple-Geräte ab
openssl x509 -req -in certs/server/server.csr -days 825 \
  -CA certs/selfsigned-ca/ca.crt -CAkey certs/selfsigned-ca/ca.key -CAcreateserial \
  -out certs/server/server.crt \
  -extfile <(printf "subjectAltName=%s\nkeyUsage=digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n" "$SAN") 2>/dev/null

rm -f certs/server/server.csr
# Der Nginx-Master liest den Schlüssel als root – 600 genügt.
chmod 600 certs/server/server.key certs/selfsigned-ca/ca.key

echo "Zertifikat für ${FQDN} erstellt (SAN: ${SAN})."
echo "CA zum Import auf den Geräten: certs/selfsigned-ca/ca.crt"
