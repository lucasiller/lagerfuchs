# 6 · Betrieb

## 6.1 Automatischer Start

Zwei Mechanismen, die sich ergänzen:

1. **Restart-Policy der Container** (`unless-stopped` in Dev, `always` in Prod) zusammen mit
   `systemctl enable docker`: Nach einem Neustart des Servers startet Docker alle Container wieder.
   Das ist bereits aktiv, sobald `install.sh` den Stack einmal gestartet hat.
2. **systemd-Unit** (optional): definierter Start/Stopp und Sichtbarkeit in `systemctl`.

Die Befehle in diesem Dokument laufen im Installationsverzeichnis (`cd /opt/lagerfuchs`) und mit
`sudo`, sofern der Benutzer nicht in der Gruppe `docker` ist.

```bash
cd /opt/lagerfuchs
sudo cp deploy/systemd/lagerfuchs.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now lagerfuchs
```

Startreihenfolge innerhalb des Stacks: Das Backend wartet per `depends_on: condition: service_healthy`
auf die Datenbank und führt vor dem Start die Schema-Migrationen aus.

Test: `sudo reboot`, danach `docker compose ps` – alle Container müssen wieder `healthy` sein.

## 6.2 Backup-Konzept

### Was gesichert werden muss

| Was | Wo | Wie |
|-----|----|-----|
| Datenbank (alle Fachdaten, Historie, Audit-Trail) | Volume `db-data` | `pg_dump` über `scripts/backup.sh` |
| Konfiguration und Geheimnisse | `.env`, `certs/` | Archiv über `scripts/backup.sh` |
| Anwendung | Images in der GitHub Container Registry | kein eigenes Backup nötig – `install.sh --version X.Y.Z` stellt jede Version wieder her |

Container und Images müssen **nicht** gesichert werden – sie lassen sich jederzeit neu laden.

### Anwendungs-Backup

```bash
sudo bash scripts/backup.sh
ls -lh /var/backups/lagerfuchs
```

Das Skript erstellt im laufenden Betrieb einen konsistenten Dump, prüft dessen Lesbarkeit, schreibt
Prüfsummen und entfernt Sicherungen, die älter als 14 Tage sind (`RETENTION_DAYS`).

**Täglich automatisch um 02:30 Uhr:** Den Timer richtet `install.sh` bei der Erstinstallation auf
Nachfrage ein. Kontrolle:

```bash
systemctl list-timers lagerfuchs-backup.timer
```

Wurde er damals übersprungen, nachträglich einrichten:

```bash
sudo cp deploy/systemd/lagerfuchs-backup.* /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now lagerfuchs-backup.timer
```

Aufbewahrungsdauer und Zielverzeichnis stehen als `RETENTION_DAYS` und `BACKUP_DIR` in
`/etc/systemd/system/lagerfuchs-backup.service`.

Kontrolle des letzten Laufs: `journalctl -u lagerfuchs-backup.service -n 30`

**Wichtig:** `/var/backups/lagerfuchs` liegt auf demselben Server. Das Verzeichnis muss deshalb
zusätzlich von einer vorhandenen Backup-Software erfasst oder auf einen anderen Speicher kopiert werden
(3-2-1-Regel). Das Konfigurationsarchiv enthält Geheimnisse und ist entsprechend zu schützen.

### Restore

```bash
sudo bash scripts/restore.sh /var/backups/lucasiller/lagerfuchs-db-<zeitstempel>.dump
```

Das Skript hält das Backend an, ersetzt den Datenbankinhalt in einer Transaktion und startet den
Stack wieder. Ein Restore sollte **regelmäßig geübt** werden – am besten auf einem separaten
Testserver (Dump einspielen, Anwendung prüfen).

**Vollständige Wiederherstellung oder Umzug auf einen neuen Server:**

1. Lagerfuchs in derselben Version installieren (`install.sh --version X.Y.Z`,
   [Dokument 3](03-installation-lagerfuchs.md)).
2. `.env` und `certs/` aus dem Konfigurationsarchiv zurückspielen und den Stack neu starten:

   ```bash
   cd /opt/lagerfuchs
   sudo tar -xzf /pfad/zu/lagerfuchs-config-<zeitstempel>.tar.gz
   sudo docker compose up -d --force-recreate
   ```

3. Den Datenbank-Dump mit `restore.sh` einspielen.

Ohne das Konfigurationsarchiv geht es auch mit der neu erzeugten `.env`; dann sind aber in der
Oberfläche gespeicherte Passwörter (z. B. des LDAP-Dienstkontos) nicht mehr lesbar und müssen neu
eingegeben werden.

### Backup des Servers

Bei einer virtuellen Maschine ergänzen Snapshots (vor Änderungen; alte Snapshots löschen, sie
kosten Platz und Leistung) und eine Sicherung durch die Virtualisierungsplattform das
Anwendungs-Backup. Da sich die gesamte Umgebung aus Installationsskript, `.env` und Dump
wiederherstellen lässt, ist der Server selbst ersetzbar – das Anwendungs-Backup ist das
eigentlich wichtige.

## 6.3 Logging

- Alle Container schreiben nach stdout/stderr; Docker speichert die Logs rotierend
  (10 MB × 5 Dateien je Container).
- Das Backend loggt **strukturiert als JSON**: jede Anfrage mit Methode, Pfad, Status, Dauer,
  Client-IP und `request_id`; Anmeldeversuche (erfolgreich/fehlgeschlagen) mit Benutzername und IP.
  Passwörter und Sitzungstoken werden nie geloggt.
- Jeder Audit-Eintrag erscheint zusätzlich als Zeile des Loggers `lagerfuchs.audit` – im zentralen Logging
  liegt damit ein zweiter Beleg außerhalb der Datenbank.
- Fachliche Änderungen stehen zusätzlich dauerhaft im Audit-Trail der Datenbank.

```bash
docker compose logs -f --tail=100 backend
docker compose logs --since=1h proxy
docker compose logs backend | grep '"msg": "Anmeldung fehlgeschlagen"'
docker compose logs --no-log-prefix backend | jq -R 'fromjson? | select(.status >= 500)'
```

**Zentrales Logging:** In `compose.prod.yaml` ist ein auskommentiertes Beispiel für
den `syslog`-Treiber enthalten; alternativ `gelf` (Graylog) oder ein Log-Shipper (Promtail, Fluent
Bit, Filebeat), der `/var/lib/docker/containers` liest. Die JSON-Struktur lässt sich dort ohne
Parser-Regeln auswerten.

## 6.4 Monitoring

| Ebene | Mittel |
|-------|--------|
| Container | Docker-Healthchecks für `db`, `backend`, `proxy` (und `frontend` in Prod): `docker compose ps` |
| Anwendung von außen | `GET https://<fqdn>/api/v1/health/ready` → 200, wenn Backend **und** Datenbank arbeiten; `…/health/live` prüft nur den Prozess |
| Proxy | `GET http://<fqdn>/healthz` |
| Metriken | Das Backend stellt Prometheus-Metriken unter `http://backend:8000/metrics` bereit (Anfragen, Latenzen, Statuscodes). Der Endpunkt ist bewusst nur im Docker-Netz erreichbar. Bei mehreren uvicorn-Workern liefert jeder Abruf die Zähler eines Workers. |
| Host | CPU, RAM, Disk (`/var/lib/docker`, `/var/backups`), Zertifikatsablauf |
| Backup | Alter der neuesten Datei in `/var/backups/lagerfuchs` überwachen |

Anbindung an vorhandene Werkzeuge:

- **Checkmk / Zabbix / Icinga:** HTTP-Check auf `/api/v1/health/ready`, Zertifikats-Check auf 443,
  Agent für Host-Metriken und Docker-Container, Dateialter-Check für Backups.
- **Prometheus/Grafana:** Prometheus als weiteren Container im Netz `frontend` betreiben und
  `backend:8000/metrics` abfragen; optional `postgres-exporter` und `node-exporter`.

Schnelle manuelle Kontrolle:

```bash
docker compose ps
docker stats --no-stream
curl -fsS https://<fqdn>/api/v1/health/ready
df -h / /var/lib/docker
```

## 6.5 Updates

**Anwendung:**

```bash
sudo bash /opt/lagerfuchs/install.sh                   # neueste Version
sudo bash /opt/lagerfuchs/install.sh --version X.Y.Z   # bestimmte Version
```

Das Skript legt zuerst ein Backup an, lädt die neuen Images, tauscht die Container aus und wartet,
bis das Backend bereit ist; Schemaänderungen laufen dabei automatisch. `.env` und Zertifikate
bleiben unverändert. Neue Versionen und ihre Änderungen stehen unter
<https://github.com/lucasiller/lagerfuchs/releases> – wer benachrichtigt werden möchte, abonniert
dort *Watch → Custom → Releases*.

Zurückrollen: `install.sh --version <vorherige-version>`. Hat die neuere Version das Schema
verändert, vorher das Backup vom Update mit `restore.sh` einspielen.

**Basis-Images:** Die Release-Images enthalten Python bzw. Nginx in der beim Release aktuellen
Fassung; Sicherheitskorrekturen daran kommen mit neuen Lagerfuchs-Versionen. PostgreSQL und der
Proxy (`postgres:17-alpine`, `nginx:1.30-alpine`) erhalten Patchlevel-Updates auch ohne neue
Version, etwa monatlich:

```bash
cd /opt/lagerfuchs
sudo docker compose pull db proxy
sudo docker compose up -d
sudo docker image prune -f
```

PostgreSQL-**Hauptversionen** (17 → 18) erfordern Dump und Restore und sollten zuerst auf einem
Testserver geprobt werden.

**Betriebssystem:** Sicherheitsupdates laufen automatisch; Neustarts nach Kernel-Updates im
Wartungsfenster (`/var/run/reboot-required`).

## 6.6 Zertifikat erneuern

Am einfachsten mit dem Installationsskript – es prüft auch, ob Zertifikat und Schlüssel
zusammenpassen:

```bash
sudo bash /opt/lagerfuchs/install.sh --cert neu.crt --key neu.key
```

Oder von Hand: neues Zertifikat (mit Zwischenzertifikaten) und Schlüssel nach
`certs/server/server.crt` und `server.key` kopieren, dann:

```bash
sudo docker compose exec proxy nginx -t && sudo docker compose exec proxy nginx -s reload
```

Das selbst signierte Serverzertifikat aus `gen-cert.sh` gilt 825 Tage. Zum Erneuern
`sudo bash scripts/gen-cert.sh <fqdn>` erneut ausführen und den Proxy wie oben neu laden. Die CA
bleibt dabei erhalten, auf den Geräten ist kein neuer Import nötig.

Weiter mit [8 · Design, Schnellbuchung, Web-App, Teams, Etiketten und Import](08-webapp-und-teams.md).
