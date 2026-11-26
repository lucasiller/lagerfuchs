# 3 · Installation

Lagerfuchs läuft als kleiner Docker-Stack (Reverse Proxy, Frontend, Backend, PostgreSQL) auf einem
eigenen Linux-Server. Das Installationsskript [install.sh](../install.sh) erledigt die Einrichtung
in einem Schritt und dient später auch für Updates.

## 3.1 Voraussetzungen

| Was | Empfehlung |
|-----|------------|
| Server | Linux-Server (virtuell oder physisch), z. B. Ubuntu Server 24.04 LTS oder Debian 12, `amd64` oder `arm64` |
| Ressourcen | sinnvolles Minimum: 2 vCPU, 4 GB RAM, 20 GB Disk (zuzüglich Platz für Backups) |
| Software | Docker Engine mit Compose-Plugin (`docker compose`), `curl`, `tar`, `openssl`. Fehlt Docker, bietet das Skript die Installation über das offizielle Skript von get.docker.com an |
| DNS | ein Name, unter dem Lagerfuchs erreichbar sein soll, z. B. `lagerfuchs.example.org` |
| Netz | eingehend 443/tcp (HTTPS) und 80/tcp (Umleitung auf HTTPS); ausgehend Zugriff auf GitHub und `ghcr.io` – ohne Internetzugang siehe 3.8 |
| Anmeldung | für den Start nichts – Active Directory (LDAP) oder Microsoft Entra ID werden nach der Installation in der Oberfläche eingerichtet |

Optional, für den Dauerbetrieb aber empfohlen: den Server vorher wie in
[Dokument 2](02-server-grundkonfiguration.md) härten (Firewall, SSH, automatische Updates).

## 3.2 Schnellinstallation

```bash
curl -fsSL https://raw.githubusercontent.com/lucasiller/lagerfuchs/main/install.sh | sudo bash
```

Wer das Skript vorher lesen möchte:

```bash
curl -fsSLO https://raw.githubusercontent.com/lucasiller/lagerfuchs/main/install.sh
less install.sh
sudo bash install.sh
```

Das Skript fragt nur nach der Adresse (FQDN) und optional nach einem eigenen Zertifikat. Es

1. prüft die Voraussetzungen (Docker, Compose-Plugin),
2. lädt die neueste Version (bzw. die mit `--version` gewählte) nach `/opt/lagerfuchs`,
3. legt die `.env` an – mit zufällig erzeugten Passwörtern und Schlüsseln, nur für root lesbar –
   und setzt `AUTH_MODE=local`,
4. übernimmt ein eigenes Zertifikat oder erzeugt ein selbst signiertes (3.4),
5. lädt die fertigen Images `ghcr.io/lucasiller/lagerfuchs-backend` und `…-frontend` und startet
   den Stack; das Backend führt dabei die Datenbankmigrationen aus,
6. richtet den lokalen Administrator `admin` ein (Passwort mit mindestens 14 Zeichen) und
7. bietet ein tägliches Backup um 02:30 Uhr nach `/var/backups/lagerfuchs` an (systemd-Timer,
   siehe [Dokument 6](06-betrieb.md)).

Am Ende nennt es die Adresse und die nächsten Schritte.

## 3.3 Optionen

| Option | Bedeutung |
|--------|-----------|
| `--dir PFAD` | Installationsverzeichnis (Standard: `/opt/lagerfuchs`) |
| `--version X.Y.Z` | bestimmte Version statt der neuesten |
| `--server-name FQDN` | Adresse, unter der Lagerfuchs erreichbar ist (sonst Rückfrage) |
| `--cert DATEI` | eigenes Serverzertifikat (PEM, mit Zwischenzertifikaten) |
| `--key DATEI` | privater Schlüssel dazu (PEM, ohne Passwort) |
| `--images DATEI` | Images aus einem Archiv laden statt aus dem Internet (Offline-Server, 3.8) |
| `--no-backup` | vor einem Update kein Backup anlegen |
| `--no-admin` | lokalen Administrator nicht einrichten |
| `-y`, `--yes` | keine Rückfragen, Standardwerte verwenden |
| `-h`, `--help` | Hilfe anzeigen |

Bei der Schnellinstallation werden Optionen nach `bash -s --` angehängt:

```bash
curl -fsSL https://raw.githubusercontent.com/lucasiller/lagerfuchs/main/install.sh \
  | sudo bash -s -- --server-name lagerfuchs.example.org
```

Alle weiteren Einstellungen (Ports, Zeitzone, Sitzungsdauer, Einbettung in Teams …) stehen mit
Erläuterungen in `/opt/lagerfuchs/.env`. Nach einer Änderung:
`cd /opt/lagerfuchs && sudo docker compose up -d`.

## 3.4 Zertifikat

Der Reverse Proxy erwartet `certs/server/server.crt` (mit Zwischenzertifikaten) und
`certs/server/server.key` im Installationsverzeichnis.

**Eigenes Zertifikat** (empfohlen) – aus der PKI der eigenen Organisation oder von einer
öffentlichen Zertifizierungsstelle. Der Name aus `--server-name` muss als *Subject Alternative
Name* im Zertifikat stehen:

```bash
sudo bash install.sh --cert lagerfuchs.crt --key lagerfuchs.key
```

Das Skript prüft, ob Zertifikat und Schlüssel zusammenpassen. Derselbe Aufruf tauscht später ein
abgelaufenes Zertifikat aus; alternativ die Dateien ersetzen und den Proxy neu laden
([Dokument 6, Abschnitt 6.6](06-betrieb.md)). Let's Encrypt ist in
[Dokument 9, Abschnitt 9.5](09-azure-und-entra.md) beschrieben.

**Selbst signiert** – wird bei der Rückfrage kein Zertifikat angegeben, erzeugt
[scripts/gen-cert.sh](../scripts/gen-cert.sh) eine eigene kleine Zertifizierungsstelle (CA) und
damit ein Serverzertifikat. Browser warnen dann, bis die CA auf dem Gerät als vertrauenswürdig
importiert ist. Die CA liegt in `/opt/lagerfuchs/certs/selfsigned-ca/ca.crt` (nur diese Datei
weitergeben, **nie** `ca.key`):

```bash
scp <admin>@lagerfuchs.example.org:/opt/lagerfuchs/certs/selfsigned-ca/ca.crt lagerfuchs-ca.crt
```

| Gerät | Import |
|-------|--------|
| Windows | `certutil -addstore -user Root lagerfuchs-ca.crt` (nur für den eigenen Benutzer) oder per Gruppenrichtlinie bzw. Geräteverwaltung verteilen |
| macOS | Datei doppelklicken → Schlüsselbundverwaltung → Zertifikat öffnen → *Vertrauen: Immer vertrauen* |
| iPhone / iPad | Datei per Mail oder AirDrop öffnen → *Einstellungen → Profil geladen → Installieren*, danach unter *Allgemein → Info → Zertifikatsvertrauenseinstellungen* einschalten |
| Android | *Einstellungen → Sicherheit → Verschlüsselung und Anmeldedaten → Zertifikat installieren → CA-Zertifikat* (Bezeichnungen je nach Hersteller leicht unterschiedlich) |

Firefox nutzt einen eigenen Zertifikatsspeicher (*Einstellungen → Datenschutz & Sicherheit →
Zertifikate anzeigen → Zertifizierungsstellen → Importieren*). Sobald mehr als eine Handvoll Geräte
im Spiel ist, ist ein eigenes Zertifikat deutlich weniger Aufwand.

## 3.5 Erste Anmeldung

![Anmeldeseite](bilder/01-anmeldung.png)

1. `https://lagerfuchs.example.org` aufrufen und als `admin` mit dem eben gesetzten Passwort
   anmelden. Wurde der Administrator übersprungen (`--no-admin` oder ohne Terminal), nachholen mit
   `cd /opt/lagerfuchs && sudo docker compose exec backend python -m app.cli local-admin`.
2. Unter *Einstellungen → Anmeldung* Active Directory (LDAP) oder Microsoft Entra ID einrichten und
   testen ([Dokument 5](05-ldap-active-directory.md), [Dokument 9](09-azure-und-entra.md),
   [Dokument 11, Abschnitt 11.4](11-berechtigungen-einstellungen-ptouch.md)). Bis dahin kann sich
   nur der lokale Administrator anmelden.
3. Unter *Stammdaten* Standorte, Lagerorte und Kategorien anlegen, dann Artikel erfassen oder per
   CSV importieren ([Dokument 8, Abschnitt 8.6](08-webapp-und-teams.md)).

Kontrolle auf dem Server:

```bash
cd /opt/lagerfuchs
sudo docker compose ps                                  # db, backend, proxy: healthy
curl -fsS https://lagerfuchs.example.org/api/v1/health/ready
```

## 3.6 Update

Derselbe Aufruf aktualisiert eine bestehende Installation auf die neueste Version:

```bash
sudo bash /opt/lagerfuchs/install.sh                    # oder: … --version X.Y.Z
```

Vorher legt das Skript ein Backup an (abschaltbar mit `--no-backup`). `.env` und Zertifikate
bleiben unverändert; Schemaänderungen führt das Backend beim Start automatisch aus. Was in einer
Version neu ist, steht in den Release-Notes auf GitHub. Zurückrollen: siehe
[Dokument 6, Abschnitt 6.5](06-betrieb.md).

## 3.7 Daten übernehmen oder Server umziehen

Auf dem alten Server `sudo bash scripts/backup.sh` ausführen, auf dem neuen Server Lagerfuchs
installieren, dann die Sicherung einspielen – Ablauf in [Dokument 6, Abschnitt 6.2](06-betrieb.md).

## 3.8 Server ohne Internetzugang

Jedem [GitHub-Release](https://github.com/lucasiller/lagerfuchs/releases) liegen das
Installationsskript, ein Archiv mit allen Images (`lagerfuchs-images-X.Y.Z-amd64.tar.gz`) und
Prüfsummen (`SHA256SUMS`) bei. Auf einem Rechner mit Internetzugang herunterladen, dazu das
Quellarchiv des Releases (*Source code (tar.gz)*), alles auf den Server kopieren und dort:

```bash
sha256sum -c SHA256SUMS --ignore-missing
tar -xzf lagerfuchs-X.Y.Z.tar.gz
cd lagerfuchs-X.Y.Z
sudo bash install.sh --images ../lagerfuchs-images-X.Y.Z-amd64.tar.gz --version X.Y.Z
```

Liegt das Skript in einer vollständigen Kopie des Repositorys, verwendet es diese und lädt nichts
von GitHub. Docker Engine und Compose-Plugin müssen vorher installiert sein. Für Updates dieselben
Schritte mit der neuen Version.

## 3.9 Deinstallation

```bash
cd /opt/lagerfuchs
sudo docker compose down              # Container stoppen und entfernen, Daten bleiben erhalten
sudo docker compose down -v           # ACHTUNG: löscht zusätzlich die Datenbank unwiderruflich
```

Vor `down -v` ein Backup anlegen und vom Server herunterkopieren. Danach lassen sich bei Bedarf
der Backup-Timer (`sudo systemctl disable --now lagerfuchs-backup.timer`, Dateien
`/etc/systemd/system/lagerfuchs-backup.*`), das Verzeichnis `/opt/lagerfuchs` und die Backups in
`/var/backups/lagerfuchs` entfernen.

## 3.10 Entwicklung / aus dem Quellcode bauen

Für die Entwicklung läuft derselbe Stack mit Hot-Reload und einem Test-LDAP an Stelle des Active
Directory. Voraussetzung: Docker mit Compose-Plugin, z. B. Docker Desktop oder ein Linux-Rechner.

```bash
git clone https://github.com/lucasiller/lagerfuchs.git
cd lagerfuchs
cp .env.example .env
bash scripts/gen-cert.sh lagerfuchs.lab.local
```

In der `.env` bleibt `COMPOSE_FILE=compose.yaml:compose.dev.yaml` stehen – dadurch genügt überall
ein schlichtes `docker compose …` ohne `-f`-Parameter. Zu setzen sind `POSTGRES_PASSWORD`,
`DB_APP_PASSWORD`, `JWT_SECRET` und `LDAP_BIND_PASSWORD` (z. B. mit `openssl rand -hex 24`).
`lagerfuchs.lab.local` in die Hosts-Datei eintragen (`127.0.0.1` bzw. Adresse des Docker-Hosts).

```bash
docker compose up -d --build
docker compose exec backend python -m app.seed       # Demodaten
```

Die Demodaten umfassen drei Standorte mit Lagerorten, Hersteller und 13 Beispielartikel samt
Anfangsbeständen. Der Test-LDAP enthält je einen Benutzer pro Rolle sowie einen Benutzer ohne
Lagerfuchs-Gruppe; Benutzernamen und Passwort stehen in
[dev/ldap/bootstrap.ldif](../dev/ldap/bootstrap.ldif):

| Benutzer | Gruppe | Rolle |
|----------|--------|-------|
| `admin.demo` | lagerfuchs-admins | Administrator |
| `lager.demo` | lagerfuchs-lagerverwalter | Lagerverwalter |
| `leser.demo` | lagerfuchs-leser | Leser |
| `gast.demo` | – | Anmeldung wird abgelehnt |

Die Anwendung ist dann unter `https://lagerfuchs.lab.local` erreichbar, die API-Dokumentation
(Swagger/OpenAPI) unter `https://lagerfuchs.lab.local/api/docs`.

- **Backend:** Der Quellcode ist in den Container gemountet; uvicorn lädt Änderungen automatisch neu.
- **Frontend:** Vite-Dev-Server mit Hot-Reload, erreichbar über den Proxy.
- **Tests:** `docker compose exec backend pytest`
- **Typprüfung Frontend:** `docker compose exec frontend npm run typecheck`
- **LDAP-Anbindung prüfen:** `docker compose exec backend python -m app.cli ldap-test admin.demo`
- **Neue Python-/npm-Pakete:** `requirements.txt` bzw. `package.json` anpassen, dann
  `docker compose up -d --build` (festgeschriebene Versionen: [Dokument 10, Abschnitt 10.4](10-sicherheit.md)).
- **Schemaänderung:** Modell in `backend/app/infrastructure/db/models.py` ändern, dann
  `docker compose exec backend alembic revision --autogenerate -m "beschreibung"`, die erzeugte
  Datei prüfen und einchecken.
- **Produktions-Images lokal bauen:** in der `.env` `COMPOSE_FILE=compose.yaml:compose.prod.yaml`
  setzen und `docker compose up -d --build` – dann laufen die unveränderlichen Produktions-Images
  (ohne Test-LDAP).
- **Zurücksetzen:** `docker compose down -v` löscht Datenbank und Test-LDAP; danach wie oben neu
  starten.

Weiter mit [4 · Architektur und Datenmodell](04-architektur.md).
