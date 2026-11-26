<p align="center">
  <img src="docs/bilder/logo-wordmark.svg" alt="Lagerfuchs" width="420">
</p>

<p align="center">
  <b>Lagerverwaltung für IT-Infrastruktur – selbst gehostet, in fünf Minuten installiert.</b><br>
  Kabel, SFP-Module, Transceiver, Server- und Storage-Komponenten, Ersatzteile und Werkzeug
  über mehrere Standorte hinweg – mit QR-Etiketten und Schnellbuchung am Handy.
</p>

> **English:** Lagerfuchs is a self-hosted inventory app for IT infrastructure parts across multiple
> sites, with QR labels and mobile quick booking. UI and docs are currently in German.

![Dashboard](docs/bilder/02-dashboard.png)

## Was Lagerfuchs kann

- **Bestand je Lagerort** über beliebig viele Standorte, mit Mindestbeständen und Warnungen
- **Schnellbuchung am Handy**: QR-Code scannen, Menge wählen – Entnahme, Eingang, Umlagerung
- **Etiketten** mit QR-Code, aus dem Browser oder als Vorlage für Brother P-touch Editor
- **Anmeldung** über Active Directory (LDAP/LDAPS) oder Microsoft Entra ID, plus lokaler Administrator
- **Berechtigungen je Standort** über AD- oder Entra-Gruppen
- **Unveränderliche Historie**: jede Buchung und Änderung im Audit-Trail
- **CSV-Import/-Export**, installierbar als App (PWA), nutzbar als Teams-Tab
- **Alles bleibt bei dir**: keine Cloud, keine Telemetrie, keine externen Schriften oder Skripte

## Installation

Linux-Server (z. B. Ubuntu 24.04 oder Debian 12, amd64 oder arm64), 2 CPU-Kerne, 4 GB RAM, ein DNS-Name.
Fehlt Docker, bietet das Skript an, es zu installieren.

```bash
curl -fsSL https://raw.githubusercontent.com/lucasiller/lagerfuchs/main/install.sh | sudo bash
```

Das Skript fragt nach Servername und Zertifikat (oder erzeugt ein selbst signiertes), setzt alle
Passwörter, lädt die fertigen Images, startet Lagerfuchs und legt den lokalen Administrator an.

**Update** (vorher automatisches Backup): `sudo bash /opt/lagerfuchs/install.sh`

Offline-Server, eigenes Zertifikat, alle Optionen: [Installationsanleitung](docs/03-installation-lagerfuchs.md).

## Entwicklung

```bash
git clone https://github.com/lucasiller/lagerfuchs.git && cd lagerfuchs
cp .env.example .env
bash scripts/gen-cert.sh lagerfuchs.localhost
docker compose up -d --build
docker compose exec backend python -m app.seed   # Demodaten
```

## Lizenz

[GNU Affero General Public License v3.0](LICENSE): frei nutzbar, veränderbar und weitergebbar.
Wer eine veränderte Fassung als Dienst anbietet, muss deren Quellcode offenlegen.
