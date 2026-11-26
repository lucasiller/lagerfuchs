#!/usr/bin/env bash
# =============================================================================
# Lagerfuchs – Grundeinrichtung eines frischen Ubuntu Server 24.04 LTS
#
#   sudo bash scripts/setup-host.sh [admin-benutzer]
#
# Für einen frischen Server vor der Installation mit install.sh (optional):
#   - Systemupdates, Basispakete, Zeitzone
#   - automatische Sicherheitsupdates
#   - SSH-Härtung, Firewall (ufw), fail2ban
#   - Docker Engine + Compose-Plugin aus dem offiziellen Docker-Repository
# Das Skript ist idempotent und kann gefahrlos erneut ausgeführt werden.
# =============================================================================
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Bitte mit sudo ausführen." >&2
  exit 1
fi

ADMIN_USER="${1:-${SUDO_USER:-}}"
TIMEZONE="${TIMEZONE:-Europe/Berlin}"
if [[ -z "$ADMIN_USER" || "$ADMIN_USER" == "root" ]]; then
  echo "Aufruf: sudo bash scripts/setup-host.sh <admin-benutzer>" >&2
  exit 1
fi
ADMIN_HOME="$(getent passwd "$ADMIN_USER" | cut -d: -f6)"

export DEBIAN_FRONTEND=noninteractive

echo "==> [1/7] Systemupdates und Basispakete"
apt-get update
apt-get -y full-upgrade
apt-get -y install ca-certificates curl gnupg git openssl ufw fail2ban unattended-upgrades \
  apt-listchanges chrony htop jq
# Gasttreiber nur auf VMware-VMs
if [[ "$(systemd-detect-virt 2>/dev/null || true)" == vmware ]]; then apt-get -y install open-vm-tools; fi

echo "==> [2/7] Zeitzone und Zeitsynchronisation"
timedatectl set-timezone "$TIMEZONE"
systemctl enable --now chrony

echo "==> [3/7] Automatische Sicherheitsupdates"
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT::Periodic::AutocleanInterval "7";
EOF

echo "==> [4/7] SSH-Härtung"
SSHD_DROPIN=/etc/ssh/sshd_config.d/10-lagerfuchs-hardening.conf
if [[ -s "$ADMIN_HOME/.ssh/authorized_keys" ]]; then
  PASSWORD_AUTH=no
else
  # Kein SSH-Schlüssel hinterlegt: Passwort-Login bleibt aktiv, damit man sich nicht aussperrt.
  PASSWORD_AUTH=yes
  echo "    WARNUNG: Für $ADMIN_USER ist kein SSH-Schlüssel hinterlegt."
  echo "    Passwort-Anmeldung bleibt aktiv. Schlüssel hinterlegen und Skript erneut ausführen."
fi
cat > "$SSHD_DROPIN" <<EOF
# Verwaltet durch scripts/setup-host.sh
PermitRootLogin no
PasswordAuthentication $PASSWORD_AUTH
KbdInteractiveAuthentication no
PubkeyAuthentication yes
X11Forwarding no
MaxAuthTries 4
AllowUsers $ADMIN_USER
EOF
sshd -t
# restart statt reload: unter Ubuntu 24.04 läuft ssh per Socket-Aktivierung evtl. noch nicht
systemctl restart ssh

echo "==> [5/7] Firewall (ufw) und fail2ban"
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable
cat > /etc/fail2ban/jail.d/sshd.local <<'EOF'
[sshd]
enabled = true
maxretry = 5
bantime = 1h
EOF
systemctl enable --now fail2ban
systemctl restart fail2ban

echo "==> [6/7] Docker Engine und Compose-Plugin"
if ! command -v docker >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  if curl -fsSL --connect-timeout 20 https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc; then
    # Bevorzugt: aktuelle Pakete aus dem offiziellen Docker-Repository
    chmod a+r /etc/apt/keyrings/docker.asc
    # shellcheck disable=SC1091
    . /etc/os-release
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
      > /etc/apt/sources.list.d/docker.list
    apt-get update
    apt-get -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  else
    # download.docker.com ist nicht erreichbar – typisch hinter einem Proxy, der eine Anmeldung
    # verlangt (HTTP 407) oder die Adresse sperrt. Die Ubuntu-Paketquellen funktionieren dort
    # in der Regel trotzdem; sie liefern Docker, Compose und Buildx in etwas älteren Versionen.
    echo "    HINWEIS: download.docker.com nicht erreichbar – Docker wird aus den Ubuntu-Paketquellen installiert."
    rm -f /etc/apt/keyrings/docker.asc /etc/apt/sources.list.d/docker.list
    apt-get -y install docker.io docker-compose-v2 docker-buildx
  fi
fi
# Log-Rotation als Standard für alle Container, Container überleben Daemon-Neustarts
if [[ ! -f /etc/docker/daemon.json ]]; then
  cat > /etc/docker/daemon.json <<'EOF'
{
  "log-driver": "json-file",
  "log-opts": { "max-size": "10m", "max-file": "5" },
  "live-restore": true
}
EOF
  systemctl restart docker
fi
systemctl enable docker containerd
# Achtung: Mitglieder der Gruppe "docker" haben faktisch Root-Rechte auf dem Host.
usermod -aG docker "$ADMIN_USER"

echo "==> [7/7] Verzeichnisse"
install -d -o "$ADMIN_USER" -g "$ADMIN_USER" /opt/lagerfuchs
install -d -m 0750 -o root -g "$ADMIN_USER" /var/backups/lagerfuchs

echo
echo "Fertig. Versionen:"
docker --version
docker compose version
git --version
echo
echo "Bitte einmal ab- und wieder anmelden, damit die Gruppe 'docker' für $ADMIN_USER aktiv wird."
