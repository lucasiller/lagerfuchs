#!/usr/bin/env bash
# =============================================================================
# Lagerfuchs – Installation und Update auf einem Linux-Server mit Docker
#
#   curl -fsSL https://raw.githubusercontent.com/lucasiller/lagerfuchs/main/install.sh | sudo bash
#
# oder aus einem heruntergeladenen Release bzw. einer Git-Kopie:
#
#   sudo bash install.sh [Optionen]
#
# Erstinstallation: fragt den Servernamen ab, erzeugt alle Passwörter und Schlüssel, stellt ein
# Zertifikat bereit (eigenes oder selbst signiertes), lädt die fertigen Images, startet Lagerfuchs
# und richtet den lokalen Administrator ein.
# Erneuter Aufruf: Update auf die neueste (oder mit --version gewählte) Version, vorher Backup.
# Die .env und die Zertifikate bleiben dabei unverändert.
#
# Optionen:
#   --dir PFAD           Installationsverzeichnis (Standard: /opt/lagerfuchs)
#   --version X.Y.Z      bestimmte Version statt der neuesten
#   --server-name FQDN   Adresse, unter der Lagerfuchs erreichbar ist (sonst Rückfrage)
#   --cert DATEI         eigenes Serverzertifikat (PEM, mit Zwischenzertifikaten)
#   --key DATEI          privater Schlüssel dazu (PEM, ohne Passwort)
#   --images DATEI       Images aus einem Archiv laden statt aus dem Internet (Offline-Server)
#   --no-backup          vor einem Update kein Backup anlegen
#   --no-admin           lokalen Administrator nicht einrichten
#   -y, --yes            keine Rückfragen, Standardwerte verwenden
#   -h, --help           diese Hilfe
# =============================================================================
set -euo pipefail

REPO="${LAGERFUCHS_REPO:-lucasiller/lagerfuchs}"
DIR=/opt/lagerfuchs
VERSION=""
SERVER_NAME=""
CERT=""
KEY=""
IMAGES=""
BACKUP=1
ADMIN=1
ASSUME_YES=0

# --- Ausgabe und Rückfragen ---------------------------------------------------
if [[ -t 1 ]]; then B=$'\e[1m'; G=$'\e[32m'; Y=$'\e[33m'; R=$'\e[31m'; N=$'\e[0m'; else B="" G="" Y="" R="" N=""; fi
step() { echo; echo "${B}==> $*${N}"; }
info() { echo "    $*"; }
warn() { echo "${Y}    Hinweis: $*${N}"; }
die() { echo "${R}Fehler: $*${N}" >&2; exit 1; }

# Bei "curl … | bash" ist stdin das Skript selbst – Rückfragen kommen deshalb vom Terminal.
HAVE_TTY=0
if [[ -r /dev/tty ]] && { : </dev/tty; } 2>/dev/null; then HAVE_TTY=1; fi

ask() { # ask VARIABLE "Frage" "Standardwert"
  local __var=$1 __prompt=$2 __default=${3:-} __answer=""
  if [[ $ASSUME_YES -eq 0 && $HAVE_TTY -eq 1 ]]; then
    read -r -p "    $__prompt${__default:+ [$__default]}: " __answer </dev/tty || true
  fi
  printf -v "$__var" '%s' "${__answer:-$__default}"
}

confirm() { # confirm "Frage" → 0 bei Ja (Standard: Ja)
  local answer
  ask answer "$1 (J/n)" "j"
  [[ ! $answer =~ ^[nN] ]]
}

usage() { sed -n '2,/^# ====/p' "$0" | sed -e 's/^# \{0,1\}//' -e '/^====/d'; exit 0; }

while [[ $# -gt 0 ]]; do
  case $1 in
    --dir) DIR=${2:?}; shift 2 ;;
    --version) VERSION=${2#v}; shift 2 ;;
    --server-name) SERVER_NAME=${2:?}; shift 2 ;;
    --cert) CERT=${2:?}; shift 2 ;;
    --key) KEY=${2:?}; shift 2 ;;
    --images) IMAGES=${2:?}; shift 2 ;;
    --no-backup) BACKUP=0; shift ;;
    --no-admin) ADMIN=0; shift ;;
    -y | --yes) ASSUME_YES=1; shift ;;
    -h | --help) usage ;;
    *) die "Unbekannte Option: $1 (Hilfe: --help)" ;;
  esac
done

[[ $EUID -eq 0 ]] || die "Bitte mit sudo bzw. als root ausführen."
if [[ -n $CERT && -z $KEY || -z $CERT && -n $KEY ]]; then die "--cert und --key nur zusammen angeben."; fi
[[ -z $IMAGES || -r $IMAGES ]] || die "Image-Archiv nicht lesbar: $IMAGES"

echo "${B}Lagerfuchs – Installation${N}"

# --- 1. Voraussetzungen -------------------------------------------------------
step "Voraussetzungen prüfen"
for tool in curl tar openssl; do
  command -v "$tool" >/dev/null || die "$tool fehlt – bitte über die Paketverwaltung installieren."
done

if ! command -v docker >/dev/null; then
  warn "Docker ist nicht installiert."
  if [[ -n $IMAGES ]]; then
    die "Für die Offline-Installation Docker Engine und das Compose-Plugin zuerst installieren."
  fi
  if confirm "Docker jetzt mit dem offiziellen Installationsskript (get.docker.com) installieren?"; then
    curl -fsSL https://get.docker.com | sh
    systemctl enable --now docker
  else
    die "Docker installieren (https://docs.docker.com/engine/install/) und das Skript erneut starten."
  fi
fi
docker compose version >/dev/null 2>&1 || die "Das Docker-Compose-Plugin (docker compose) fehlt."
docker info >/dev/null 2>&1 || die "Der Docker-Dienst läuft nicht (systemctl start docker)."
info "Docker $(docker version --format '{{.Server.Version}}'), $(docker compose version --short 2>/dev/null || echo Compose)"

# --- 2. Version und Dateien ---------------------------------------------------
step "Lagerfuchs-Dateien bereitstellen"
UPDATE=0
FIRST_RUN=1
[[ -f $DIR/.env ]] && UPDATE=1
[[ -f $DIR/.installed ]] && FIRST_RUN=0

if [[ -z $VERSION ]]; then
  if [[ -n $IMAGES ]]; then
    die "Bei --images bitte die Version mit --version angeben (steht im Namen des Archivs)."
  fi
  VERSION=$(curl -fsSL "https://api.github.com/repos/$REPO/releases/latest" 2>/dev/null |
    sed -n 's/.*"tag_name": *"v\{0,1\}\([^"]*\)".*/\1/p' | head -n1) || true
  [[ -n $VERSION ]] || die "Neueste Version nicht ermittelbar (kein Internet?). Mit --version angeben."
fi
info "Version $VERSION"

# Liegt das Skript in einer vollständigen Kopie (Release-Archiv, git clone), diese verwenden –
# sonst das Release von GitHub laden.
SRC=""
SELF_DIR=""
if [[ -f ${BASH_SOURCE[0]:-} ]]; then SELF_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); fi
if [[ -n $SELF_DIR && -f $SELF_DIR/compose.yaml && -d $SELF_DIR/proxy ]]; then
  SRC=$SELF_DIR
else
  TMP=$(mktemp -d)
  trap 'rm -rf "$TMP"' EXIT
  curl -fsSL "https://github.com/$REPO/archive/refs/tags/v$VERSION.tar.gz" | tar -xz -C "$TMP" --strip-components=1 ||
    die "Release v$VERSION konnte nicht geladen werden."
  SRC=$TMP
fi

mkdir -p "$DIR"
if [[ $(cd "$SRC" && pwd) != $(cd "$DIR" && pwd) ]]; then
  # Nur was der Betrieb braucht – .env und Zertifikate bleiben unberührt
  for item in compose.yaml compose.prod.yaml .env.example install.sh proxy scripts deploy/systemd LICENSE; do
    [[ -e $SRC/$item ]] || continue
    mkdir -p "$DIR/$(dirname "$item")"
    rm -rf "${DIR:?}/$item"
    cp -a "$SRC/$item" "$DIR/$item"
  done
fi
mkdir -p "$DIR/certs/server" "$DIR/certs/ca"
cd "$DIR"
info "Verzeichnis $DIR"

set_env() { # set_env SCHLÜSSEL WERT – ersetzt eine Zeile (auch auskommentiert) oder hängt sie an
  local key=$1 value=$2
  if grep -qE "^#? ?$key=" .env; then
    value=${value//\\/\\\\}
    value=${value//|/\\|}
    value=${value//&/\\&}
    sed -i -E "0,/^#? ?$key=.*/s||$key=$value|" .env
  else
    echo "$key=$value" >>.env
  fi
}

# --- 3. Konfiguration ---------------------------------------------------------
if [[ $UPDATE -eq 1 ]]; then
  step "Update der bestehenden Installation"
  OLD=$(sed -n 's/^APP_VERSION=//p' .env)
  info "von ${OLD:-?} auf $VERSION"
  if [[ $BACKUP -eq 1 && -n $(docker compose ps -q db 2>/dev/null) ]]; then
    info "Backup vor dem Update …"
    bash scripts/backup.sh | sed 's/^/    /'
  fi
  set_env APP_VERSION "$VERSION"
else
  step "Konfiguration"
  if [[ -z $SERVER_NAME ]]; then
    ask SERVER_NAME "Adresse (FQDN), unter der Lagerfuchs erreichbar sein soll" "$(hostname -f 2>/dev/null || hostname)"
  fi
  [[ $SERVER_NAME =~ ^[A-Za-z0-9.-]+$ ]] || die "Ungültiger Servername: $SERVER_NAME"

  cp .env.example .env
  chmod 600 .env
  set_env COMPOSE_FILE compose.yaml:compose.prod.yaml
  set_env APP_ENV production
  set_env APP_VERSION "$VERSION"
  set_env SERVER_NAME "$SERVER_NAME"
  set_env POSTGRES_PASSWORD "$(openssl rand -hex 24)"
  set_env DB_APP_PASSWORD "$(openssl rand -hex 24)"
  set_env JWT_SECRET "$(openssl rand -hex 32)"
  # Zunächst nur der lokale Administrator; LDAP oder Entra danach in der Oberfläche einrichten
  set_env AUTH_MODE local
  # Die Werte des Test-LDAP aus der Vorlage gelten hier nicht
  sed -i -E 's/^(LDAP_(URI|BIND_DN|BIND_PASSWORD|USER_BASE_DN|USER_FILTER|GROUP_BASE_DN|GROUP_FILTER|ATTR_DISPLAY_NAME|ATTR_MAIL|GROUP_ADMIN|GROUP_MANAGER|GROUP_READER)=)/# \1/' .env
  TZ_HOST=$(timedatectl show -p Timezone --value 2>/dev/null || true)
  if [[ -n $TZ_HOST ]]; then set_env TZ "$TZ_HOST"; fi
  info "Servername $SERVER_NAME, Passwörter und Schlüssel erzeugt (.env, nur für root lesbar)"
fi

# --- 4. Zertifikat ------------------------------------------------------------
install_cert() { # install_cert ZERTIFIKAT SCHLÜSSEL
  [[ -r $1 ]] || die "Zertifikat nicht lesbar: $1"
  [[ -r $2 ]] || die "Schlüssel nicht lesbar: $2"
  openssl x509 -in "$1" -noout >/dev/null 2>&1 || die "$1 ist kein PEM-Zertifikat."
  [[ $(openssl x509 -in "$1" -noout -pubkey | openssl sha256) == $(openssl pkey -in "$2" -pubout 2>/dev/null | openssl sha256) ]] ||
    die "Zertifikat und Schlüssel passen nicht zusammen (oder der Schlüssel hat ein Passwort)."
  install -m 644 "$1" certs/server/server.crt
  install -m 600 "$2" certs/server/server.key
  info "übernommen, gültig bis $(openssl x509 -in certs/server/server.crt -noout -enddate | cut -d= -f2)"
}

if [[ -n $CERT ]]; then
  step "Zertifikat"
  install_cert "$CERT" "$KEY"
elif [[ ! -s certs/server/server.crt ]]; then
  step "Zertifikat"
  ask CERT "Pfad zu einem eigenen Zertifikat (PEM, mit Zwischenzertifikaten) – leer = selbst signiert" ""
  if [[ -n $CERT ]]; then
    ask KEY "Pfad zum privaten Schlüssel" ""
    install_cert "$CERT" "$KEY"
  else
    NAME=$(sed -n 's/^SERVER_NAME=//p' .env)
    IP=$(hostname -I 2>/dev/null | awk '{print $1}')
    bash scripts/gen-cert.sh "$NAME" "$IP" | sed 's/^/    /'
  fi
fi
# --- 5. Images und Start ------------------------------------------------------
step "Images laden"
if [[ -n $IMAGES ]]; then
  gunzip -c "$IMAGES" | docker load | sed 's/^/    /'
else
  docker compose pull --quiet
  info "fertig"
fi

step "Lagerfuchs starten"
docker compose up -d --no-build --remove-orphans --force-recreate 2>&1 | sed 's/^/    /'

info "warte, bis das Backend bereit ist …"
for _ in $(seq 1 60); do
  status=$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q backend)" 2>/dev/null || echo starting)
  [[ $status == healthy ]] && break
  sleep 3
done
if [[ $status != healthy ]]; then
  docker compose logs --tail 30 backend | sed 's/^/    /'
  die "Das Backend ist nicht gestartet (siehe Log oben: docker compose logs backend)."
fi
info "${G}läuft${N}"

# --- 6. Lokaler Administrator und Backup --------------------------------------
if [[ $FIRST_RUN -eq 1 && $ADMIN -eq 1 ]]; then
  step "Lokaler Administrator"
  if [[ $HAVE_TTY -eq 1 && $ASSUME_YES -eq 0 ]]; then
    info "Benutzername: admin – bitte ein Passwort festlegen (mindestens 14 Zeichen)."
    docker compose exec backend python -m app.cli local-admin </dev/tty || warn "nicht eingerichtet – später nachholen (siehe unten)."
  else
    warn "ohne Terminal nicht möglich – nachholen mit: cd $DIR && docker compose exec backend python -m app.cli local-admin"
  fi
fi

if [[ $FIRST_RUN -eq 1 && -d /etc/systemd/system ]] && command -v systemctl >/dev/null; then
  if confirm "Tägliches Backup (02:30 Uhr, nach /var/backups/lagerfuchs) einrichten?"; then
    for unit in lagerfuchs-backup.service lagerfuchs-backup.timer; do
      sed "s#/opt/lagerfuchs#$DIR#g" "deploy/systemd/$unit" >"/etc/systemd/system/$unit"
    done
    systemctl daemon-reload
    systemctl enable --now lagerfuchs-backup.timer >/dev/null
    info "eingerichtet (systemctl list-timers lagerfuchs-backup.timer)"
  fi
fi

# --- Fertig -------------------------------------------------------------------
NAME=$(sed -n 's/^SERVER_NAME=//p' .env)
PORT=$(sed -n 's/^HTTPS_PORT=//p' .env)
URL="https://$NAME"
if [[ -n $PORT && $PORT != 443 ]]; then URL="$URL:$PORT"; fi
touch .installed
echo
echo "${G}${B}Lagerfuchs $VERSION ist bereit: $URL${N}"
if [[ $FIRST_RUN -eq 1 ]]; then
  cat <<EOF

    Nächste Schritte:
    1. $URL aufrufen und als "admin" anmelden.
    2. Unter Einstellungen → Anmeldung Active Directory (LDAP) oder Microsoft Entra ID
       einrichten. Bis dahin kann sich nur der lokale Administrator anmelden.
    3. Unter Stammdaten Standorte, Lagerorte und Kategorien anlegen.
EOF
  if [[ -f certs/selfsigned-ca/ca.crt && -z $CERT ]]; then
    cat <<EOF

    Das Zertifikat ist selbst signiert. Damit Browser und Handys nicht warnen, die CA
    $DIR/certs/selfsigned-ca/ca.crt auf den Geräten als vertrauenswürdig importieren
    oder ein eigenes Zertifikat hinterlegen: sudo bash $DIR/install.sh --cert … --key …
EOF
  fi
  cat <<EOF

    Update auf eine neue Version:  sudo bash $DIR/install.sh
    Dokumentation:                 https://github.com/$REPO#readme
EOF
fi
