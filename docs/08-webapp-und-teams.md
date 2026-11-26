# 8 · Design, Schnellbuchung, Web-App, Teams, Etiketten und Import

## 8.1 Gestaltung

Die Oberfläche ist ruhig und großzügig gestaltet: viel Weißraum, große Radien, klare Typografie.
Die Farben stammen aus der Bildmarke – Petrol als Primärfarbe, Fuchs-Orange nur als kleiner Akzent.

| Element | Umsetzung | CSS-Variable |
|---------|-----------|--------------|
| Primärfarbe | Petrol `#183a4a` für Überschriften, Navigation, Hauptaktionen | `--brand` |
| Dunkle Variante | `#0f2a37`, z. B. für Schaltflächen beim Überfahren | `--brand-dark` |
| Helle Variante | `#e6eff2` für Hervorhebungen, aktive Einträge, Hinweisflächen | `--brand-soft` |
| Akzent | Fuchs-Orange `#e8742c`, sparsam: „fuchs“ in der Wortmarke (Kopfzeile, Anmeldeseite) | `--accent` |
| Text | Grau `#3c3c3c` auf hellem Grund `#f5f5f7` | `--text`, `--bg` |
| Schrift | die Systemschrift des Geräts (SF Pro, Segoe UI, Roboto …) – keine Webfonts, kein externer Abruf | `--font-head`, `--font-body` |
| Abschnittstitel | Versalien mit Laufweite | – |

**Eigene Farben:** Alle Werte stehen als Variablen am Anfang von
[frontend/src/styles.css](../frontend/src/styles.css). Wer Lagerfuchs an das eigene
Erscheinungsbild anpassen möchte, ändert dort `--brand`, `--brand-dark`, `--brand-soft` und
`--accent`; alle Bereiche der Oberfläche übernehmen die Werte. Auf ausreichenden Kontrast zu Weiß
achten (Schrift auf Schaltflächen in `--brand`). Die Farbe der Browserleiste steht zusätzlich als
`theme_color` in [frontend/public/manifest.json](../frontend/public/manifest.json) und als
`theme-color` in `frontend/index.html`, die Akzentfarbe des Teams-Tabs als `accentColor` in
[deploy/teams/manifest.json](../deploy/teams/manifest.json). Danach das Frontend-Image neu bauen
(siehe [Dokument 3, Abschnitt 3.10](03-installation-lagerfuchs.md)).

**Eigene Schrift:** Soll statt der Systemschrift eine Hausschrift erscheinen, die Webfont-Dateien
nach `frontend/public/` legen, per `@font-face` einbinden und den Namen in `--font-head` bzw.
`--font-body` voranstellen. Lizenzpflichtige Schriften gehören nicht in ein öffentliches
Repository.

**Logo:** Die Bildmarke ist ein geometrischer Fuchskopf in Orange auf einer Petrol-Fläche mit
abgerundeten Ecken: [frontend/public/logo.svg](../frontend/public/logo.svg), mit Wortmarke
[frontend/public/logo-wordmark.svg](../frontend/public/logo-wordmark.svg).

Die PNG-Varianten (App-Icons für Web-App und iOS, Teams-Icons in Farbe und als Umriss) erzeugt
[scripts/make-icons.ps1](../scripts/make-icons.ps1) aus derselben Geometrie wie `logo.svg`
(Windows-PowerShell, nutzt `System.Drawing`):

```powershell
powershell -File scripts/make-icons.ps1 -Repo .
```

Ergebnis: `frontend/public/icons/` (`icon-192.png`, `icon-512.png`, `icon-maskable-512.png`,
`apple-touch-icon.png`) und `deploy/teams/` (`color.png`, `outline.png`). Wer das Logo oder die
Farben ändert, passt die Punkte bzw. Farbwerte in `logo.svg` und im Skript gemeinsam an und erzeugt
die Icons neu.

## 8.2 Schnellbuchung: Entnahme, Wareneingang, Umlagerung

<p>
  <img src="bilder/20-handy-buchen.png" alt="Startansicht der Schnellbuchung" width="200">
  <img src="bilder/21-handy-suche.png" alt="Suche" width="200">
  <img src="bilder/22-handy-entnahme.png" alt="Entnahme: Lagerort und Menge" width="200">
  <img src="bilder/23-handy-umlagern.png" alt="Umlagerung: von und nach" width="200">
</p>

*Schnellbuchung auf dem Handy: Startansicht, Suche, Entnahme, Umlagerung.*

Seite `/entnahme` (in der Navigation „Buchen“) – gedacht für den Moment am Schrank, mit einer Hand
am Handy. Oben wird die Art gewählt: **Entnahme**, **Eingang** oder **Umlagern**. Der Ablauf ist
immer derselbe:

1. **Suchen oder scannen.** Das Suchfeld ist sofort aktiv. Die Taste rechts im Suchfeld öffnet
   den Kamera-Scanner (8.5). Ein Barcode-Scanner, der wie eine Tastatur tippt und mit Enter
   abschließt, öffnet den Artikel ebenfalls direkt.
2. **Antippen.** Die Trefferliste zeigt Bezeichnung, Nummer und Gesamtbestand.
3. **Lagerort und Menge.**
   - *Entnahme:* Der Lagerort ist vorausgewählt (zuletzt benutzter, sonst der mit dem größten Bestand).
   - *Eingang:* Als Ziel sind die Lagerorte vorgeschlagen, an denen der Artikel schon liegt, sowie
     das zuletzt benutzte Ziel; alle anderen stehen in der Auswahlliste.
   - *Umlagern:* Quelle wie bei der Entnahme, Ziel wie beim Eingang.
   - Die Art lässt sich auch im Blatt noch wechseln (Entnahme · Eingang · Umlagern) – etwa nach
     einem QR-Scan, um neue Ware einzubuchen. Hat der Artikel keinen Bestand, führt der Hinweis
     „Neue Ware einbuchen“ direkt zum Eingang.
   - Menge über große Plus/Minus-Tasten oder die Schnelltasten **+1 · +2 · +5 · +10**, die auf die
     Menge addieren (bei Entnahme und Umlagerung höchstens bis zum Bestand).
4. **Buchen.** Ein Knopf, fertig.

Zusätzlich:

- **Zuletzt gebucht:** Die eigenen letzten Artikel der gewählten Art stehen ohne Suche bereit.
- **Rückgängig:** Nach der Buchung erscheint für einige Sekunden „Rückgängig“. Das erzeugt eine
  Gegenbuchung mit der Referenz „Storno Buchung #…“ – die Historie bleibt vollständig, es wird
  nichts gelöscht (siehe [Dokument 10](10-sicherheit.md)).
- **Referenz** (Ticket, Lieferschein) ist optional und mit einem Tipp einblendbar.
- Die Rolle **Leser** sieht Bestände je Lagerort, kann aber nicht buchen.

Auf schmalen Bildschirmen ersetzt eine Tableiste am unteren Rand die Navigation; „Buchen“ steht
dort an erster Stelle, alle weiteren Bereiche liegen unter „Mehr“. Dialoge erscheinen als Blatt
von unten.

## 8.3 Als Web-App auf Handy und Tablet

<img src="bilder/24-handy-mehr.png" alt="Bereich Mehr auf dem Handy" width="200">

Lagerfuchs ist eine installierbare Web-App (Manifest: [frontend/public/manifest.json](../frontend/public/manifest.json)).
Nach der Installation startet sie ohne Browserleiste direkt in der Entnahme.

| Gerät | Installation |
|-------|--------------|
| iPhone / iPad (Safari) | Teilen-Symbol → „Zum Home-Bildschirm“ |
| Android (Chrome, Edge) | Menü → „App installieren“ bzw. „Zum Startbildschirm hinzufügen“ |
| Windows / macOS (Edge, Chrome) | Symbol „App installieren“ in der Adressleiste |

Voraussetzungen:

- Das Gerät muss den Server **erreichen** (z. B. über das WLAN der Organisation oder per VPN).
  Ein Server, der nur auf einem Entwicklungsrechner läuft (etwa in einer VM hinter NAT), ist von
  Handys aus meist nicht erreichbar.
- Das Gerät muss dem **Zertifikat vertrauen**. Mit einem Zertifikat einer öffentlichen
  Zertifizierungsstelle oder der eigenen, auf verwalteten Geräten verteilten PKI ist das gegeben;
  die selbst signierte CA aus `install.sh` muss auf jedem Gerät einzeln importiert werden
  ([Dokument 3, Abschnitt 3.4](03-installation-lagerfuchs.md)).

Hinweise:

- Die Anmeldung bleibt erhalten, bis die Sitzung durch Inaktivität (Standard 2 Stunden) oder die
  Höchstdauer (Standard 12 Stunden) endet – auch wenn die App zwischendurch geschlossen wird.
  Auf gemeinsam genutzten Geräten am Ende „Abmelden“ wählen.
- Die App arbeitet **nicht offline** – Bestände müssen stimmen, deshalb wird jede Buchung direkt
  am Server ausgeführt.

## 8.4 Einbindung in Microsoft Teams

Lagerfuchs kann als persönliche App mit den Tabs *Entnahme*, *Artikel* und *Dashboard* in Teams
erscheinen. Teams lädt dafür die Lagerfuchs-Seiten in einem eingebetteten Fenster; die Anwendung und
alle Daten bleiben auf dem eigenen Server.

### Schritt 1 – Einbettung erlauben

Standardmäßig darf Lagerfuchs nicht in fremde Seiten eingebettet werden. In der `.env` freigeben:

```dotenv
FRAME_ANCESTORS="'self' https://teams.microsoft.com https://*.teams.microsoft.com https://*.cloud.microsoft https://*.office.com https://*.microsoft365.com"
```

In derselben Datei außerdem `COOKIE_SAMESITE=none` setzen: Im Teams-Tab ist Lagerfuchs in eine fremde
Seite eingebettet, und nur so sendet der Browser dort das Sitzungs-Cookie mit.

```bash
cd /opt/lagerfuchs && sudo docker compose up -d proxy backend
```

### Schritt 2 – App-Paket bauen

```bash
bash scripts/build-teams-package.sh lagerfuchs.example.org "Name der Organisation oder Abteilung"
```

Das Skript liegt im Installationsverzeichnis und braucht `python3`.

Das erzeugt `deploy/teams/lagerfuchs-teams.zip` aus
[deploy/teams/manifest.json](../deploy/teams/manifest.json) und den beiden Icons.

### Schritt 3 – In Teams bereitstellen

- **Für alle:** Teams Admin Center → *Teams-Apps → Apps verwalten → Hochladen* (durch die
  Teams-Administration), anschließend per Richtlinie zuweisen oder anheften.
- **Zum Testen:** in Teams *Apps → Apps verwalten → App hochladen → Benutzerdefinierte App
  hochladen* – nur möglich, wenn das Hochladen eigener Apps im Mandanten erlaubt ist.

### Voraussetzungen und Grenzen

- Der Teams-Client lädt die Seite **vom Gerät des Benutzers** aus. Der Server muss also von dort
  erreichbar sein und ein vertrauenswürdiges Zertifikat haben – wie bei der Web-App. Steht der
  Server nur im internen Netz, funktioniert Teams auf dem Handy nur im internen WLAN oder per VPN.
- Die Anmeldung erfolgt im Tab mit dem AD-Konto. Eine automatische Anmeldung über das
  Teams-Konto (Single Sign-On) ist nicht eingerichtet; sie würde eine Entra-ID-App-Registrierung
  voraussetzen und damit eine Cloud-Abhängigkeit einführen.
- **Datenfluss:** An Microsoft geht nur das App-Paket (Name, Beschreibung, Icons, Adresse des
  Servers). Bestände, Buchungen und Anmeldedaten laufen direkt zwischen Gerät und Lagerfuchs.
- Das Hochladen eigener Apps und die Verwendung des Namens/Icons im Mandanten sind mit der
  Teams-Administration abzustimmen.
- In einer Entwicklungsumgebung lässt sich die Teams-Einbindung nur prüfen, wenn der Teams-Client
  auf demselben Rechner läuft und die selbst signierte CA dort importiert ist.

## 8.5 Etiketten und Kamera-Scan

![Druck-Menü der Etikettenseite](bilder/05-etiketten-druckmenue.png)

![Vorschau der Etiketten](bilder/06-etiketten-vorschau.png)

**Etiketten drucken** (Seite *Etiketten*): Artikel auswählen, Format und Anzahl wählen, drucken.
Jedes Etikett trägt einen QR-Code, die Artikelnummer, die Bezeichnung sowie Kabellänge und
Kategorie – gedacht zum Aufkleben auf die Box oder das Fach.

| Format | Gedacht für |
|--------|-------------|
| A4-Bogen, 3 × 8 (70 × 37 mm) | Etikettenbögen wie Avery Zweckform 3474 |
| A4-Bogen, 2 × 7 (99,1 × 38,1 mm) | Etikettenbögen wie Avery L7163 |
| 62 × 29 mm, 50 × 25 mm | Etikettendrucker (ein Etikett je Seite) |

Im Druckdialog **Skalierung 100 %** und **Ränder: keine** wählen. Vor dem ersten größeren Druck
ein Blatt auf Normalpapier drucken und gegen den Bogen halten; je nach Drucker kann ein kleiner
Versatz bleiben.

**Was im QR-Code steht:** die Adresse `https://<Lagerfuchs>/s/<Artikelnummer>`. Das hat zwei Vorteile:

- Mit der **normalen Kamera-App** des Handys gescannt, öffnet sich Lagerfuchs direkt mit diesem
  Artikel in der Schnellbuchung (nach der Anmeldung, falls nötig). Es startet als Entnahme; für
  Zugang oder Umlagerung oben im Blatt auf „Eingang“ bzw. „Umlagern“ tippen.
- Der **Scanner in Lagerfuchs** liest dasselbe Etikett und bleibt in der gewählten Buchungsart.

Die Adresse wird auf der Etikettenseite eingestellt („Adresse im QR-Code“) und muss die sein,
unter der die Handys Lagerfuchs erreichen – also der endgültige Name, nicht die Adresse eines Testservers.
Ändert sich der Name später, müssen die Etiketten neu gedruckt werden; die Artikelnummer selbst
bleibt im Code lesbar, der Scanner in Lagerfuchs funktioniert deshalb weiter.

**Brother P-touch:** Statt aus dem Browser zu drucken, lassen sich Dateien für P-touch Editor
herunterladen (fertiges Etikett `.lbx` oder Datenliste `.csv`) – siehe
[Dokument 11, Abschnitt 11.3](11-berechtigungen-einstellungen-ptouch.md). Die Adresse im QR-Code
wird seitdem zentral unter *Einstellungen → Etiketten und P-touch* gepflegt.

**Kamera-Scan:** Die Kamera funktioniert nur über HTTPS und nach Freigabe im Browser. Auf Android
und am PC (Chrome, Edge) erkennt der Scanner QR-Codes und Strichcodes; auf iPhone und iPad
QR-Codes. Es werden keine Bilder gespeichert oder übertragen. Im Teams-Tab hängt der Kamerazugriff
vom Teams-Client ab und ist nicht geprüft.

## 8.6 Import und Export

![Import und Export](bilder/13-import-export.png)

Seite *Import/Export*. Format: CSV mit Semikolon, UTF-8 – öffnet sich direkt in Excel.
Der Import liest auch Dateien, die Excel als „CSV (Trennzeichen-getrennt)“ gespeichert hat.

**Export**

- *Artikel und Bestände:* eine Zeile je Artikel und Lagerort; kann unverändert wieder importiert werden.
- *Lagerbewegungen:* alle Buchungen mit Benutzer und Zeitpunkt, optional für einen Zeitraum.

**Import** (Lagerverwalter und Administratoren) – gedacht vor allem für den Erstbestand:

1. *Vorlage herunterladen* und in Excel füllen. Spalten: Artikelnummer, Bezeichnung, Kategorie,
   Hersteller, Beschreibung, Seriennummer, Kabellaenge_m, Einheit, Mindestbestand, Bemerkungen,
   Standort, Lagerort, Bestand. Nur „Artikelnummer“ ist immer Pflicht; für neue Artikel zusätzlich
   Bezeichnung und Kategorie.
2. Datei auswählen – sie wird sofort **geprüft**, ohne etwas zu speichern. Die Übersicht zeigt,
   was angelegt, geändert und gebucht würde, und nennt Fehler mit Zeilennummer.
3. *Jetzt importieren* speichert – aber nur, wenn die Datei fehlerfrei ist (alles oder nichts).

Regeln:

| Fall | Verhalten |
|------|-----------|
| Artikelnummer unbekannt | Artikel wird angelegt |
| Artikelnummer bekannt | Artikel wird geändert – nur Spalten, die in der Datei gefüllt sind |
| Kategorie oder Hersteller unbekannt | wird angelegt |
| Standort oder Lagerort unbekannt | Fehler – vorher unter *Stammdaten* anlegen |
| Bestand, Artikel hat dort noch keinen | wird als Wareneingang mit Referenz „Import“ gebucht |
| Bestand, Artikel hat dort schon welchen | bleibt unverändert, Hinweis in der Übersicht |

Bestände werden beim Import also nie überschrieben. Korrekturen laufen über Buchungen, damit die
Historie stimmt. Höchstens 5000 Zeilen je Datei.
