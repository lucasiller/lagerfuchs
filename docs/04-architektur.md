# 4 · Architektur und Datenmodell

## 4.1 Container und Netzwerke

```mermaid
flowchart LR
    B[Browser] -- "HTTPS 443" --> P[proxy<br/>Nginx, TLS]
    subgraph Docker-Host
        P -- "/" --> F[frontend<br/>React]
        P -- "/api/" --> A[backend<br/>FastAPI]
        A --> D[(db<br/>PostgreSQL)]
    end
    A -- "LDAPS 636" --> AD[Active Directory]
```

| Container | Image | Aufgabe | Netz |
|-----------|-------|---------|------|
| `proxy` | `nginx:1.30-alpine` | TLS-Terminierung, Routing, Rate-Limit für die Anmeldung, Security-Header | frontend |
| `frontend` | eigenes Image | Prod: statische Dateien (Nginx ohne Root-Rechte) · Dev: Vite-Dev-Server | frontend |
| `backend` | eigenes Image | REST-API, Geschäftslogik, LDAP-Anmeldung, Migrationen | frontend, backend |
| `db` | `postgres:17-alpine` | Datenhaltung, Volume `db-data` | backend |
| `ldap` (nur Dev) | `osixia/openldap` | Ersatz für das Active Directory | backend |

Nur der Proxy veröffentlicht Ports (80/443). Die Datenbank liegt in einem eigenen Netz, das der
Proxy nicht erreicht.

**Nginx statt Traefik:** Der Stack hat eine feste, kleine Zahl von Diensten und nutzt Zertifikate
einer eigenen PKI (oder selbst signiert) als Dateien. Dafür ist eine statische
Nginx-Konfiguration am einfachsten zu prüfen und zu betreiben; Traefiks Stärken (automatische
Service-Erkennung, ACME) werden hier nicht gebraucht, und der Docker-Socket muss nicht in einen Container gemountet werden.

## 4.2 Schichten im Backend (Clean Architecture)

```text
api/             HTTP: Endpunkte, Schemas (OpenAPI), Rollenprüfung
  │  ruft auf
application/     Anwendungsfälle und Geschäftsregeln (Buchung, Löschregeln, Rollenermittlung)
  │  verwendet
domain/          Fachbegriffe ohne Framework: Rollen, Bewegungsarten, Fehler, Port „Verzeichnisdienst“
  ▲  implementiert
infrastructure/  PostgreSQL (SQLAlchemy-Modelle), LDAP-Client
```

- Abhängigkeiten zeigen nach innen: `domain` kennt weder FastAPI noch SQLAlchemy noch LDAP.
- Der Verzeichnisdienst ist ein **Port** (`DirectoryPort`). Die Tests ersetzen ihn durch eine
  Attrappe; der Wechsel OpenLDAP (Dev) ↔ Active Directory (Prod) ist reine Konfiguration.
- Bewusste Vereinfachung: Die Anwendungsfälle verwenden die SQLAlchemy-Session direkt als
  Unit of Work, statt jede Tabelle hinter einem eigenen Repository-Interface zu verstecken. Für ein
  Projekt dieser Größe hält das den Code klein; die Geschäftsregeln liegen trotzdem an genau einer
  Stelle (`application/`).
- Fachliche Fehler (`domain/errors.py`) werden zentral in HTTP-Statuscodes übersetzt (`main.py`).

## 4.3 Datenmodell

```mermaid
erDiagram
    SITES ||--o{ STORAGE_LOCATIONS : "hat"
    CATEGORIES ||--o{ ARTICLES : "gruppiert"
    MANUFACTURERS |o--o{ ARTICLES : "liefert"
    ARTICLES ||--o{ STOCK : "liegt in"
    STORAGE_LOCATIONS ||--o{ STOCK : "enthält"
    ARTICLES ||--o{ STOCK_MOVEMENTS : "wird bewegt"
    STORAGE_LOCATIONS |o--o{ STOCK_MOVEMENTS : "Quelle"
    STORAGE_LOCATIONS |o--o{ STOCK_MOVEMENTS : "Ziel"

    SITES {
        int id PK
        string code UK "z. B. RZ1"
        string name
        text address
        bool is_active
    }
    STORAGE_LOCATIONS {
        int id PK
        int site_id FK
        string name "eindeutig je Standort"
        text description
        bool is_active
    }
    CATEGORIES {
        int id PK
        string name UK
        text description
        bool is_active
    }
    MANUFACTURERS {
        int id PK
        string name UK
    }
    ARTICLES {
        int id PK
        string article_number UK
        string name "Bezeichnung"
        int category_id FK
        int manufacturer_id FK "optional"
        text description
        string serial_number
        numeric cable_length_m
        string unit "Stk, m, Rolle"
        int min_stock
        text notes "Bemerkungen"
        jsonb attributes "frei erweiterbar"
        bool is_active
        timestamptz created_at
        timestamptz updated_at
        tsvector search_vector "generiert, GIN-Index"
    }
    STOCK {
        int id PK
        int article_id FK
        int storage_location_id FK
        int quantity "nie negativ"
    }
    STOCK_MOVEMENTS {
        bigint id PK
        string type "in, out, transfer"
        int article_id FK
        int quantity
        int source_location_id FK "bei out, transfer"
        int target_location_id FK "bei in, transfer"
        string reference
        text note
        string username
        timestamptz created_at
    }
    AUDIT_LOG {
        bigint id PK
        timestamptz created_at
        string username
        string action
        string entity_type
        string entity_id
        jsonb changes
    }
```

### Entwurfsentscheidungen

| Thema | Entscheidung |
|-------|--------------|
| Standort, Lagerort, Bestand | Keine Felder am Artikel, sondern die Tabelle `stock` (Artikel × Lagerort). Nur so kann derselbe Artikel an mehreren Standorten liegen und standortübergreifend ausgewertet werden. |
| Bestandsänderungen | Ausschließlich über Lagerbewegungen. `stock` ist der aktuelle Stand, `stock_movements` die lückenlose, unveränderliche Historie. Auch der Anfangsbestand ist ein Wareneingang. |
| Parallele Buchungen | Bestandszeilen werden per `SELECT … FOR UPDATE` gesperrt; zusätzlich verhindert ein Check-Constraint negative Bestände. |
| Mindestbestand | Gilt je Artikel über alle Standorte (Summe). |
| Erweiterbarkeit | Kategorien sind Stammdaten (keine festen Werte im Code). Kategoriespezifische Zusatzmerkmale passen in `articles.attributes` (JSONB), ohne Schemaänderung. |
| Seriennummer | Optionales Feld am Artikel – gedacht für Einzelstücke. Sollen später viele Seriennummern je Artikel geführt werden, ist eine eigene Tabelle `article_items` die passende Erweiterung. |
| Deaktivieren statt Löschen | Stammdaten werden deaktiviert. Ausnahmen: Kategorien lassen sich löschen, solange ihnen kein Artikel zugeordnet ist – auch kein deaktivierter; Lagerorte, wenn dort nichts liegt und nie gebucht wurde (die unveränderliche Buchungshistorie verweist sonst auf sie); Standorte samt ihren Lagerorten und Berechtigungsregeln, wenn das für alle ihre Lagerorte gilt. Artikel kann nur ein Administrator löschen, und nur ohne Bestand und ohne Buchungshistorie – sonst ginge die Nachvollziehbarkeit verloren. |
| Benutzer | Keine Benutzertabelle. Identität und Rolle kommen bei jeder Anmeldung aus dem AD; Buchungen und Audit-Einträge speichern den Anmeldenamen. |
| Volltextsuche | Generierte `tsvector`-Spalte mit GIN-Index (Präfixsuche) plus Teilstring-Suche in Artikelnummer, Bezeichnung, Seriennummer und Hersteller. |
| Audit-Trail | Jede schreibende Aktion erzeugt in derselben Transaktion einen `audit_log`-Eintrag mit Benutzer, Zeitstempel und Alt/Neu-Werten. |

## 4.4 Rollen und Berechtigungen

| Aktion | Leser | Lagerverwalter | Administrator |
|--------|:-----:|:--------------:|:-------------:|
| Dashboard, Artikel, Bestände, Historie ansehen | ✔ | ✔ | ✔ |
| Suche und Filter | ✔ | ✔ | ✔ |
| Artikel anlegen, bearbeiten, (de)aktivieren | – | ✔ | ✔ |
| Wareneingang, Warenausgang, Umlagerung buchen | – | ✔ | ✔ |
| Stammdaten pflegen (Standorte, Lagerorte, Kategorien, Hersteller) | – | ✔ | ✔ |
| Artikel löschen | – | – | ✔ |
| Audit-Log einsehen | – | – | ✔ |

Die Prüfung erfolgt im Backend (`api/deps.py`); das Frontend blendet nicht erlaubte Funktionen
lediglich aus.

Die Tabelle zeigt die **Grundrollen**. Zusätzlich lassen sich Zugriffsstufen je Standort vergeben
(lesend, ändernd, administrativ) – siehe [Dokument 11](11-berechtigungen-einstellungen-ptouch.md).
Standorte legen seitdem nur noch Administratoren an; Lagerorte verwaltet, wer am Standort
administrativ ist.

## 4.5 REST-API (Auszug)

![Artikelliste mit Suche und Filtern](bilder/03-artikel.png)

![Historie der Lagerbewegungen](bilder/04-lagerbewegungen.png)

*Was die API liefert, zeigt die Oberfläche: Artikelliste und Bewegungshistorie.*

Vollständig und interaktiv unter `/api/docs` (Swagger UI).

| Methode | Pfad | Beschreibung |
|---------|------|--------------|
| POST | `/api/v1/auth/login`, `/auth/logout` | Anmeldung (setzt das Sitzungs-Cookie), Abmeldung |
| GET / DELETE | `/api/v1/sessions[/{id}]` | Aktive Sitzungen, Widerruf (Administratoren) |
| GET | `/api/v1/export/articles.csv`, `/export/movements.csv` | CSV-Export |
| POST | `/api/v1/import/articles` | CSV-Import mit Probelauf |
| GET | `/api/v1/articles?q=&category_id=&manufacturer_id=&site_id=&below_min=` | Suche und Filter |
| POST / PATCH / DELETE | `/api/v1/articles[/{id}]` | Artikel anlegen, ändern, löschen |
| GET / POST | `/api/v1/movements` | Historie / Bewegung buchen |
| GET / POST / PATCH | `/api/v1/sites`, `/storage-locations`, `/categories`, `/manufacturers` | Stammdaten |
| GET | `/api/v1/dashboard` | Kennzahlen |
| GET | `/api/v1/audit` | Audit-Trail |
| GET | `/api/v1/health/live`, `/api/v1/health/ready` | Health Checks |

## 4.6 Sitzungen

Nach erfolgreicher Anmeldung legt das Backend eine Sitzung in der Datenbank an und setzt ein
`HttpOnly`-Cookie mit einem zufälligen Token. Sitzungen enden durch Abmelden, Widerruf, Inaktivität,
Höchstdauer oder Rollenentzug im AD. Passwörter werden weder gespeichert noch geloggt.
Einzelheiten: [Dokument 10 – Sicherheit](10-sicherheit.md).

Weiter mit [5 · LDAP / Active Directory](05-ldap-active-directory.md).
