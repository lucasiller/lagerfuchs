# 2 · Server-Grundkonfiguration (optional)

Lagerfuchs braucht nur einen Linux-Server mit Docker ([Dokument 3](03-installation-lagerfuchs.md)).
Für einen frischen **Ubuntu Server 24.04 LTS** – virtuell oder physisch, im eigenen Rechenzentrum
oder bei einem Hoster – bringt das Repository zusätzlich ein Skript zur Grundhärtung mit:
[scripts/setup-host.sh](../scripts/setup-host.sh). Dieses Dokument erklärt, was das Skript tut,
damit die Einrichtung nachvollziehbar bleibt. Wer seine Server nach eigenen Vorgaben einrichtet,
kann diesen Schritt überspringen.

## 2.1 SSH-Schlüssel hinterlegen (vor der Härtung)

Auf dem Arbeitsplatzrechner (Linux, macOS oder Git Bash):

```bash
ssh-keygen -t ed25519 -C "lagerfuchs-admin"
ssh-copy-id -i ~/.ssh/id_ed25519.pub <admin>@lagerfuchs.example.org
```

Unter Windows (PowerShell), wo `ssh-copy-id` fehlt:

```powershell
ssh-keygen -t ed25519 -C "lagerfuchs-admin"
type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh <admin>@lagerfuchs.example.org "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
```

Anmeldung per Schlüssel testen, **bevor** die Passwort-Anmeldung abgeschaltet wird. Das Skript
schaltet sie nur ab, wenn ein Schlüssel hinterlegt ist.

## 2.2 Skript ausführen

```bash
curl -fsSLO https://raw.githubusercontent.com/lucasiller/lagerfuchs/main/scripts/setup-host.sh
sudo bash setup-host.sh "$USER"
```

Das Argument ist der Admin-Benutzer, der sich danach noch per SSH anmelden darf. Das Skript ist
idempotent und kann gefahrlos erneut ausgeführt werden. Danach einmal ab- und wieder anmelden
(Gruppenmitgliedschaft `docker`) und Lagerfuchs wie in [Dokument 3](03-installation-lagerfuchs.md)
installieren.

## 2.3 Was das Skript einrichtet

| Bereich | Maßnahme |
|---------|----------|
| Updates | `apt full-upgrade`, danach automatische Sicherheitsupdates über `unattended-upgrades` |
| Pakete | `git`, `curl`, `openssl`, `jq`, `htop`, `chrony`, `ufw`, `fail2ban`, `open-vm-tools` (Gastwerkzeuge für VMware; auf anderen Plattformen wirkungslos) |
| Zeit | Zeitzone `Europe/Berlin` (änderbar über die Umgebungsvariable `TIMEZONE`), Zeitsynchronisation mit `chrony` (wichtig für Kerberos/LDAPS und Zertifikate) |
| SSH | kein Root-Login, nur Schlüssel-Anmeldung, nur der Admin-Benutzer (`AllowUsers`), `MaxAuthTries 4` |
| Firewall | `ufw`: eingehend alles gesperrt außer 22, 80, 443 |
| Brute-Force-Schutz | `fail2ban` für SSH (5 Versuche, 1 h Sperre) |
| Docker | Docker Engine, Buildx und Compose-Plugin aus dem offiziellen Docker-APT-Repository |
| Docker-Daemon | Log-Rotation (10 MB × 5) als Standard, `live-restore` |
| Verzeichnisse | `/opt/lagerfuchs` (Anwendung), `/var/backups/lagerfuchs` (Backups) |

Andere Zeitzone, z. B.: `sudo TIMEZONE=Europe/Vienna bash setup-host.sh "$USER"`.

### Manuelle Entsprechung der Docker-Installation

```bash
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt-get update
sudo apt-get -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable docker containerd
```

Für andere Distributionen: <https://docs.docker.com/engine/install/>.

## 2.4 Wichtige Hinweise zur Härtung

- **Docker und ufw:** Von Docker veröffentlichte Ports (`ports:` in Compose) umgehen die ufw-Regeln.
  Deshalb veröffentlicht Lagerfuchs ausschließlich 80/443 des Reverse Proxys; die Datenbank ist im
  Dev-Betrieb nur an `127.0.0.1` gebunden und in Produktion gar nicht veröffentlicht.
- **Gruppe `docker`:** Mitglieder haben faktisch Root-Rechte. Nur Administratoren aufnehmen.
- **Zeitquelle:** Gibt es eigene NTP-Server (z. B. die Domain Controller), diese in
  `/etc/chrony/chrony.conf` eintragen.
- **Server ohne Internetzugang:** Die Images lassen sich als Archiv übertragen, siehe
  [Dokument 3, Abschnitt 3.8](03-installation-lagerfuchs.md). Hinter einem HTTP-Proxy muss dieser
  für `apt` und den Docker-Daemon eingetragen werden.
- **Zusätzlich empfohlen:** Anbindung an ein vorhandenes Patch-Management, Schwachstellenscan der
  Images (z. B. `trivy`), restriktivere ufw-Regel für SSH
  (`ufw allow from <admin-netz> to any port 22`).

## 2.5 Kontrolle

```bash
docker run --rm hello-world
docker compose version
sudo ufw status verbose
sudo sshd -T | grep -E 'permitrootlogin|passwordauthentication'
systemctl is-enabled docker unattended-upgrades fail2ban
```

Bei einer virtuellen Maschine bietet sich jetzt ein Snapshot an. Weiter mit
[3 · Installation](03-installation-lagerfuchs.md).
