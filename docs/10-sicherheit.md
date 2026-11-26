# 10 · Sicherheit

Dieses Dokument beschreibt die Schutzmaßnahmen in Lagerfuchs: was sie bewirken, wo sie umgesetzt
sind und wie sie sich prüfen lassen. Es ergänzt die Server-Härtung aus
[Dokument 2](02-server-grundkonfiguration.md).

## 10.1 Sitzungen

![Aktive Sitzungen](bilder/14-sitzungen.png)

| Eigenschaft | Umsetzung |
|-------------|-----------|
| Speicherort | Nur der Server kennt die Sitzung (Tabelle `sessions`). Im Browser liegt ein zufälliges Token in einem Cookie; in der Datenbank steht davon nur der SHA-256-Hash. |
| Schutz vor Skript-Diebstahl (XSS) | Das Cookie ist `HttpOnly` – JavaScript kann es nicht lesen. Im Browser-Speicher (`localStorage`) liegt nichts Geheimes mehr. |
| Schutz vor Unterschieben | Cookie-Name mit Präfix `__Host-`, dazu `Secure` und `Path=/`: Der Browser nimmt es nur über HTTPS an, und keine Subdomain kann es überschreiben. |
| Schutz vor fremden Seiten (CSRF) | `SameSite=Lax`, **und** jede schreibende Anfrage braucht den Header `X-Requested-With: Lagerfuchs`. Eine fremde Webseite kann diesen Header nicht mitsenden. |
| Abmelden | Beendet die Sitzung auf dem Server. Ein abgegriffenes Cookie ist danach wertlos. |
| Inaktivität | Nach `SESSION_IDLE_MINUTES` (Standard 120) ohne Anfrage endet die Sitzung. |
| Höchstdauer | Nach `SESSION_MAX_HOURS` (Standard 12) ist eine neue Anmeldung nötig. |
| Rollenentzug | Bei AD-Anmeldung prüft Lagerfuchs alle `SESSION_RECHECK_MINUTES` (Standard 15) über das Dienstkonto, ob das Konto noch existiert, aktiv ist und welche Rolle es hat. Fehlt die Gruppe, endet die Sitzung; hat sich die Rolle geändert, gilt sofort die neue. |
| Widerruf | Administratoren sehen unter *Sitzungen* alle aktiven Anmeldungen und können sie einzeln beenden. Der Widerruf steht im Audit-Trail. |

Grenzen:

- Bei **Entra-Anmeldung** kann Lagerfuchs die Rolle nicht nachträglich prüfen (dafür wäre ein
  Zugriff auf Microsoft Graph nötig). Ein Entzug wirkt dort mit Ablauf der Sitzung oder durch
  Widerruf; für strengere Anforderungen `SESSION_MAX_HOURS` verkürzen.
- Ist das AD bei der Rollenprüfung kurz nicht erreichbar, bleibt die Sitzung bestehen und wird
  bei der nächsten Anfrage erneut geprüft (im Log vermerkt).
- Für den **Teams-Tab** muss `COOKIE_SAMESITE=none` gesetzt werden, weil Lagerfuchs dort in eine
  fremde Seite eingebettet ist. Der CSRF-Schutz über den Header bleibt dabei bestehen.

## 10.2 Content-Security-Policy

Der Reverse Proxy sendet mit jeder Antwort eine Richtlinie, die dem Browser vorschreibt, woher
Inhalte kommen dürfen ([proxy/templates/default.conf.template](../proxy/templates/default.conf.template)):

| Regel | Wirkung |
|-------|---------|
| `default-src 'self'`, `script-src 'self'` | Es wird nur Code ausgeführt, den Lagerfuchs selbst ausliefert. Eingeschleuster Skriptcode läuft nicht. |
| `connect-src 'self'` | Die Seite kann Daten nur an Lagerfuchs senden – nicht an fremde Server. |
| `object-src 'none'`, `base-uri 'self'`, `form-action 'self'` | Schließt weitere Umwege für eingeschleuste Inhalte. |
| `frame-ancestors …` | Wer Lagerfuchs einbetten darf (`FRAME_ANCESTORS`, Standard: niemand außer Lagerfuchs selbst). |
| `Permissions-Policy` | Von den Gerätefunktionen ist nur die Kamera erlaubt (Etiketten-Scan). |

Ausnahmen: Im Entwicklungsbetrieb erlaubt `compose.dev.yaml` Inline-Skripte, weil der
Vite-Dev-Server sie für Hot-Reload braucht. Die Swagger-Oberfläche (`/api/docs`) lädt ihre Dateien
von einem CDN und hat deshalb eine eigene Richtlinie; in Produktion ist sie standardmäßig
abgeschaltet (`API_DOCS_ENABLED`).

## 10.3 Audit-Trail und Buchungshistorie sind unveränderlich

![Audit-Log mit Filtern](bilder/12-audit-log.png)

Drei Schichten, die unabhängig voneinander greifen:

1. **Datenbank-Trigger** (Migration `0002`): `UPDATE`, `DELETE` und `TRUNCATE` auf `audit_log`
   und `stock_movements` schlagen fehl – für jeden Datenbankbenutzer, auch den Eigentümer.
2. **Eingeschränkter Anwendungsbenutzer** (`DB_APP_USER`): Die Anwendung verbindet sich nicht
   mehr als Hauptbenutzer. Ihr Benutzer darf lesen und buchen, aber weder das Schema ändern
   (keine Tabellen anlegen/löschen, keine Trigger entfernen) noch die beiden Tabellen ändern.
   Der Hauptbenutzer wird nur beim Start für Migrationen und die Rechtevergabe verwendet
   ([backend/app/dbsetup.py](../backend/app/dbsetup.py)).
3. **Kopie im Log:** Jeder Audit-Eintrag erscheint zusätzlich als JSON-Zeile des Loggers
   `lagerfuchs.audit`. Über das zentrale Logging (Dokument 6) liegt damit ein zweiter Beleg
   außerhalb der Datenbank.

Wer Administratorrechte auf dem Server selbst hat (Root, Docker), kann die Datenbank weiterhin
manipulieren – dagegen schützt nur die Kopie im zentralen Logging. In Produktion sollte sie
deshalb eingerichtet werden.

Konsequenz für den Betrieb: Fehlbuchungen werden nicht gelöscht, sondern durch eine
Gegenbuchung korrigiert (so arbeitet auch „Rückgängig“ in der Schnellbuchung).

## 10.4 Pipeline und festgeschriebene Abhängigkeiten

Die Prüfungen laufen als GitHub Actions.

**[.github/workflows/ci.yml](../.github/workflows/ci.yml)** – bei jedem Push auf `main` und jedem
Pull Request:

| Job | Prüfung |
|-----|---------|
| `backend` | `ruff` (Linting und Formatierung), Backend-Tests gegen eine echte PostgreSQL-Datenbank |
| `frontend` | `npm ci`, TypeScript-Typprüfung, Produktions-Build |
| `installer` | `shellcheck` für `install.sh` und die Skripte in `scripts/` |
| `scan` | Trivy über das Repository: bekannte Schwachstellen in Python- und npm-Paketen, Fehlkonfigurationen in Dockerfiles und Compose-Dateien, versehentlich eingecheckte Geheimnisse |

**[.github/workflows/release.yml](../.github/workflows/release.yml)** – bei einem Tag `vX.Y.Z`:

1. Backend- und Frontend-Image werden gebaut und **vor** der Veröffentlichung mit Trivy geprüft.
2. Erst danach werden sie für `amd64` und `arm64` gebaut und nach
   `ghcr.io/lucasiller/lagerfuchs-backend` bzw. `…-frontend` geladen (Tags `X.Y.Z`, `X.Y`, `latest`).
3. Es entsteht ein GitHub-Release mit `install.sh`, dem Offline-Archiv
   `lagerfuchs-images-X.Y.Z-amd64.tar.gz` und `SHA256SUMS`; die Release-Notes werden automatisch
   aus den Pull Requests erzeugt.

In beiden Workflows lassen behebbare Funde der Stufen HIGH/CRITICAL den Lauf scheitern. Eine neue
Version veröffentlichen: `git tag vX.Y.Z && git push origin vX.Y.Z`.

**Festgeschriebene Versionen:** `backend/constraints.txt` nennt die Version jedes Python-Pakets
einschließlich aller indirekten Abhängigkeiten; `frontend/package-lock.json` leistet dasselbe für
npm (`npm ci`). Jeder Build installiert damit exakt dieselben Versionen.

Abhängigkeiten aktualisieren (in der Entwicklungsumgebung aus
[Dokument 3, Abschnitt 3.10](03-installation-lagerfuchs.md), danach Tests laufen lassen und einchecken):

```bash
# Python: gewünschte Versionen in requirements.txt ändern, dann neu auflösen
: > backend/constraints.txt
docker compose build backend
docker run --rm --entrypoint pip lagerfuchs-backend:dev freeze --exclude-editable > backend/constraints.txt
docker compose build backend && docker compose up -d backend

# npm
docker compose exec frontend npm update
docker compose exec backend pytest && docker compose exec frontend npm run typecheck
```

## 10.5 Tests

```bash
docker compose exec backend pytest
```

Die Tests legen eine eigene Datenbank `<POSTGRES_DB>_test` an und prüfen unter anderem:

- Cookie-Attribute, CSRF-Schutz, Abmelden, Widerruf, Ablauf, Rollenentzug und Rollenwechsel
- den vollständigen Entra-Ablauf gegen eine Attrappe des Microsoft-Dienstes
- Buchungslogik einschließlich 20 gleichzeitiger Entnahmen (kein Überbuchen)
- dass Audit-Trail und Historie sich weder vom Eigentümer noch vom Anwendungsbenutzer ändern lassen
- dass der Anwendungsbenutzer das Schema nicht anfassen kann
- Import (Probelauf, Fehlerfall, kein Überschreiben von Beständen) und Export (Formel-Schutz)

## 10.6 Weitere Maßnahmen im Überblick

| Thema | Umsetzung |
|-------|-----------|
| Transport | TLS 1.2/1.3, HSTS, Umleitung von HTTP auf HTTPS |
| Anmeldung | Benutzer nur aus AD (LDAPS) oder Entra ID; einziges lokales Konto ist der optionale Notfall-Administrator (scrypt-Hash, Sperre nach Fehlversuchen, auf Netze beschränkbar). Rate-Limit am Proxy (10 Versuche/Minute je IP). |
| Eingaben | Validierung über Pydantic-Schemas, parametrisierte Datenbankabfragen, maskierte LDAP-Filter |
| CSV-Export | Zellen, die mit `=`, `+`, `-` oder `@` beginnen, werden entschärft (keine Formel-Ausführung in Excel) |
| Container | Kein Root im Backend und Frontend; in Produktion schreibgeschützt, ohne Linux-Capabilities, `no-new-privileges` |
| Netz | Nur der Proxy veröffentlicht Ports; die Datenbank liegt in einem eigenen Docker-Netz |
| Geheimnisse | In der `.env` (Rechte 600), nie im Repository. In der Oberfläche gepflegte Passwörter liegen verschlüsselt in der Datenbank; der Schlüssel dazu nur in der `.env` |

## 10.7 Noch offen

Bewusst nicht Teil dieses Stands, für den Produktivbetrieb aber sinnvoll:

- **Backups verschlüsseln:** Das Konfigurationsarchiv aus `backup.sh` enthält die `.env` im Klartext.
- **Azure-Zugang verengen:** SSH über Bastion oder Just-in-Time, Weboberfläche hinter VPN oder WAF.
- **Zentrales Logging einrichten**, damit die Audit-Kopie außerhalb des Servers liegt.
- **Basis-Images per Digest festschreiben** und regelmäßig aktualisieren (z. B. mit Renovate).
- **`ldap3` ablösen:** Die Bibliothek wird kaum noch gepflegt.
