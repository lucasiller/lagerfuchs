# 11 · Berechtigungen je Standort, Einstellungen und P-touch

## 11.1 Berechtigungen je Standort

![Berechtigungen je Standort](bilder/08-berechtigungen.png)

### Stufen

| Stufe | Darf am Standort |
|-------|------------------|
| **kein Zugriff** | nichts – der Standort ist unsichtbar |
| **lesend** | Bestände, Lagerorte und Bewegungen sehen, Etiketten drucken, exportieren |
| **ändernd** | zusätzlich buchen (Entnahme, Eingang, Umlagerung) |
| **administrativ** | zusätzlich die Lagerorte des Standorts anlegen und (de)aktivieren |

Dazu kommen Rechte, die nicht an einem Standort hängen:

| Wer | Darf |
|-----|------|
| Wer irgendwo **ändernd** ist | Artikel anlegen und bearbeiten, Kategorien und Hersteller pflegen, importieren |
| **Administrator** (Grundrolle aus dem Verzeichnis) | alles an allen Standorten; Standorte anlegen, Berechtigungen vergeben, Einstellungen ändern, Sitzungen widerrufen, Audit-Log einsehen, Artikel löschen |

Artikel selbst sind ein gemeinsamer Katalog und für alle sichtbar. Eingeschränkt werden die
**Bestände**: Gesamtbestand, Bestandsliste, Dashboard, Bewegungshistorie und Export zeigen nur,
was an sichtbaren Standorten liegt.

### Wie sich die Stufe ergibt

1. Anmeldung und **Grundrolle** kommen weiterhin aus dem Verzeichnis
   ([Dokument 5](05-ldap-active-directory.md), [Dokument 9](09-azure-und-entra.md)).
2. **Ohne Regel** gilt die Grundrolle für alle Standorte: Lagerverwalter = ändernd, Leser = lesend.
3. **Sobald für einen Benutzer Regeln bestehen** – für ihn selbst oder für eine seiner Gruppen –,
   gelten für ihn nur noch diese Regeln. Standorte ohne Regel sind dann unsichtbar.
4. Für einen Standort zählt zuerst die Regel für **genau diesen Standort**, sonst die Regel
   „alle Standorte“.
5. Eine Regel für den **Benutzer selbst** geht einer Gruppenregel vor (auch nach unten).
   Unter mehreren Gruppenregeln gewinnt die höchste Stufe.
6. **Administratoren** sind immer überall administrativ – sie können sich nicht aussperren.

Beispiele:

| Regeln | Ergebnis |
|--------|----------|
| keine | Lagerverwalter buchen überall, Leser sehen alles |
| Gruppe „RZ1-Team“ → RZ1 ändernd | Mitglieder buchen in RZ1 und sehen sonst nichts |
| Gruppe „RZ1-Team“ → alle Standorte lesend; → RZ1 ändernd | Mitglieder sehen alles, buchen nur in RZ1 |
| zusätzlich Benutzer „mmuster“ → RZ1 kein Zugriff | mmuster sieht RZ1 trotz Gruppe nicht |
| Benutzer „azubi“ (Grundrolle Leser) → TL ändernd | azubi bucht im Techniklager und sieht sonst nichts |

### Pflege

*Einstellungen → Berechtigungen* (nur Administratoren). Eine Regel besteht aus:

- **Für:** Benutzer (Anmeldename) oder Gruppe. Bei AD ist die Gruppe ihr vollständiger DN, bei
  Entra der Wert einer App-Rolle oder die Objekt-ID einer Gruppe. Zur Auswahl stehen alle
  Benutzer und Gruppen, die sich schon einmal angemeldet haben; andere lassen sich eintippen.
- **Standort:** ein Standort oder „Alle Standorte“.
- **Stufe.**

Änderungen gelten **sofort**, ohne neue Anmeldung. Jede Änderung steht im Audit-Trail.
Gruppenmitgliedschaften liest Lagerfuchs bei der Anmeldung und – bei AD – danach alle
`SESSION_RECHECK_MINUTES` neu; bei Entra erst mit der nächsten Anmeldung.

Jeder sieht seine eigenen Rechte unter *Einstellungen → Mein Zugang*.

Umsetzung: [backend/app/application/access.py](../backend/app/application/access.py). Die Prüfung
erfolgt bei jeder Anfrage im Backend; die Oberfläche blendet Unzulässiges lediglich aus.

## 11.2 Aufgeräumte Oberfläche und zentrale Einstellungen

![Einstellungen: Mein Zugang](bilder/07-einstellungen.png)

Die Kopfleiste enthält nur noch die fünf Bereiche für die tägliche Arbeit: **Dashboard, Buchen,
Artikel, Lagerbewegungen, Etiketten**. Alles andere liegt hinter dem Zahnrad unter
**Einstellungen** (`/einstellungen`):

| Bereich | Inhalt | Sichtbar für |
|---------|--------|--------------|
| Mein Zugang | Konto, Rolle, Rechte je Standort, Abmelden | alle |
| Stammdaten | Standorte, Lagerorte, Kategorien, Hersteller | wer mindestens einen Teil davon pflegen darf |
| Berechtigungen | Regeln je Standort | Administratoren |
| Etiketten und P-touch | Adresse im QR-Code, Standardformat, Bandbreite, Druckername | alle (ändern: Administratoren) |
| Import und Export | CSV-Dateien | alle (Import: ändernd) |
| Sitzungen | aktive Anmeldungen, Widerruf | Administratoren |
| Audit-Log | wer hat was geändert | Administratoren |

Auf dem Handy führt „Mehr“ in der Tableiste zu denselben Bereichen. Die früheren Adressen
(`/stammdaten`, `/daten`, `/sitzungen`, `/audit`) leiten weiter.

Die Einstellungen zu Etiketten liegen jetzt zentral in der Datenbank (Tabelle `app_settings`) und
gelten für alle – insbesondere die **Adresse im QR-Code**, die vorher jeder Browser für sich
gespeichert hatte.

## 11.3 Etiketten für Brother P-touch

Auf der Seite *Etiketten* gibt es im Druck-Menü neben dem Browserdruck zwei Dateien für
**P-touch Editor**:

### Fertiges Etikett (.lbx)

Je ausgewähltem Artikel entsteht eine `.lbx`-Datei – das eigene Format von P-touch Editor. Sie
enthält links den **QR-Code** (als echtes Barcode-Objekt, P-touch Editor erzeugt ihn aus dem
Inhalt) und rechts **Artikelnummer, Bezeichnung** und eine Zusatzzeile (Kabellänge, Kategorie).
Bei mehreren Artikeln kommt ein ZIP mit einer Datei je Artikel.

Verwendung: Datei in P-touch Editor öffnen (Doppelklick), Drucker und Band prüfen, drucken.
Bandbreite (12, 18, 24 oder 36 mm) und optional der Druckername werden unter
*Einstellungen → Etiketten und P-touch* festgelegt.

Eine Beispieldatei liegt unter [docs/beispiele/DAC-25G-030.lbx](beispiele/DAC-25G-030.lbx).

> **Stand der Prüfung:** Brother dokumentiert das LBX-Format nicht öffentlich, und beim Erstellen
> stand kein P-touch Editor zur Verfügung. Geprüft ist, dass die Datei ein gültiges Archiv mit
> wohlgeformtem Inhalt ist und QR-Inhalt und Texte korrekt enthält – **nicht**, dass P-touch Editor
> sie fehlerfrei öffnet und die Maße zum Band passen. Bitte zuerst die Beispieldatei öffnen. Zeigt
> der Editor einen Fehler oder ein verschobenes Layout, hilft eine vom Editor selbst gespeicherte
> `.lbx` mit gleichem Aufbau (QR-Code plus drei Textzeilen) als Vorlage für die Korrektur in
> [backend/app/infrastructure/ptouch/lbx.py](../backend/app/infrastructure/ptouch/lbx.py).

### Datenliste (.csv) für den Seriendruck

Der sichere Weg, der mit jeder Version von P-touch Editor funktioniert:

1. In P-touch Editor einmal ein Layout anlegen: ein Barcode-Objekt (Protokoll **QR-Code**) und
   Textfelder für Artikelnummer, Bezeichnung und Zusatz.
2. *Datei → Datenbank → Verbinden* und die heruntergeladene CSV wählen (Trennzeichen Semikolon,
   erste Zeile enthält Feldnamen).
3. Die Objekte mit den Spalten verknüpfen: Barcode ↔ `QR_Inhalt`, Texte ↔ `Artikelnummer`,
   `Bezeichnung`, `Zusatz`.
4. Layout speichern. Für jeden weiteren Druck genügt es, die neue CSV zu verbinden und
   „Alle Datensätze drucken“ zu wählen.

Die CSV ist in Windows-1252 kodiert, damit Umlaute in jeder Editor-Version stimmen.

### Was nicht geht

Ein Druck „auf Knopfdruck“ direkt vom Server an den P-touch ist nicht eingebaut. Er wäre nur mit
einem netzwerkfähigen Modell möglich und müsste je Modellreihe eigens umgesetzt und am Gerät
getestet werden.

## 11.4 Systemkonfiguration in der Weboberfläche

Administratoren pflegen die Anmeldung und weitere Betriebseinstellungen direkt in Lagerfuchs –
ohne die `.env` zu ändern und ohne Neustart.

### Einstellungen → Anmeldung

![Anmeldung konfigurieren](bilder/09-anmeldung-konfiguration.png)

![Ergebnis des Verbindungstests](bilder/10-anmeldung-verbindungstest.png)

- **Verfahren:** Active Directory, Microsoft Entra ID oder beides.
- **Active Directory (LDAP):** Server, StartTLS, Zertifikatsprüfung, CA-Zertifikat (als PEM-Text
  einfügbar), Dienstkonto samt Passwort, Benutzer- und Gruppenbasis, Filter, Attribute und die
  drei Rollengruppen.
- **Microsoft Entra ID:** Mandant, Anwendungs-ID, geheimer Clientschlüssel, App-Rollen bzw.
  Gruppen-IDs. Die einzutragende Umleitungs-URI wird angezeigt.
- **Verbindung testen:** prüft, ohne zu speichern – Verbindung und Dienstkonto, Benutzer- und
  Gruppenbasis, bei Entra Mandant sowie Anwendungs-ID und Schlüssel. Mit einem Anmeldenamen zeigt
  der Test zusätzlich, welche Rolle dieses Konto bekäme; mit Passwort wird auch die Anmeldung
  selbst geprüft (das Passwort wird nicht gespeichert).

### Einstellungen → System

![Systemstatus](bilder/11-system.png)

- **Status:** Version, Adresse, Anmeldeverfahren, Ablaufdatum des TLS-Zertifikats (Warnung unter
  30 Tagen), Datenbankversion, Schemastand und Größe, verwendeter Datenbankbenutzer, Zahl der
  Artikel, Buchungen, Audit-Einträge und aktiven Sitzungen.
- **Sitzungen und Anmeldeseite:** Abmeldung nach Inaktivität, Höchstdauer, Abstand der
  Rollenprüfung, Cookie-Einstellung (für den Teams-Tab) und ein **Hinweistext auf der
  Anmeldeseite**.

### Wie es zusammenspielt

| Schicht | Inhalt |
|---------|--------|
| `.env` auf dem Server | Grundwerte – und alles, was der Server zum Starten braucht: Datenbank, Geheimnisse, Servername, Zertifikat. Das bleibt bewusst außerhalb der Oberfläche. |
| Datenbank (`app_settings`) | Werte aus der Oberfläche. Sie überschreiben die `.env`; Felder, die hier geändert wurden, sind in der Oberfläche markiert. |

- **Passwörter und Schlüssel** werden verschlüsselt gespeichert. Der Schlüssel wird aus
  `JWT_SECRET` abgeleitet und liegt nur in der `.env` – ein Datenbank-Dump allein gibt die
  Geheimnisse nicht preis. Wird `JWT_SECRET` geändert, müssen sie neu eingetragen werden.
  Die Oberfläche zeigt Geheimnisse nie an, nur ob eines gesetzt ist.
- **Änderungen gelten sofort**, auf allen Serverprozessen nach spätestens zehn Sekunden.
- **Audit:** Jede Änderung steht im Audit-Trail – bei Geheimnissen nur, *dass* sie geändert wurden.

### Schutz vor dem Aussperren

1. **Test vor dem Speichern:** Ändert sich etwas an der Anmeldung, prüft Lagerfuchs die neue
   Konfiguration gegen den Verzeichnisdienst. Schlägt die Prüfung fehl, wird **nicht**
   gespeichert. „Trotzdem speichern“ gibt es nur nach ausdrücklicher Bestätigung.
2. **Notfall-Befehl** auf dem Server – verwirft alle Werte aus der Oberfläche:

   ```bash
   docker compose exec backend python -m app.cli config-reset
   ```

3. **Notfallschalter** `SYSTEM_CONFIG_LOCKED=true` in der `.env`: Werte aus der Oberfläche werden
   ignoriert, die Seite ist nur noch lesbar. Auch sinnvoll, wenn die Konfiguration ausschließlich
   über die `.env` (z. B. per Automatisierung) gepflegt werden soll.

Bereits angemeldete Benutzer bleiben bei einer Umstellung angemeldet, bis ihre Sitzung endet.

Umsetzung: [backend/app/application/sysconfig.py](../backend/app/application/sysconfig.py).
Geprüft gegen den Test-LDAP der Entwicklungsumgebung; der Entra-Test (Mandant, Anwendungs-ID,
Schlüssel) ist nur gegen eine Attrappe geprüft.

## 11.5 Lokaler Administrator

Ein einzelnes Konto mit vollen Rechten, das **nicht** aus dem Verzeichnis kommt. Alle regulären
Benutzer melden sich weiterhin über Entra ID bzw. das Active Directory an.

Wofür:

- **Ersteinrichtung:** anmelden, bevor LDAP oder Entra konfiguriert sind, und die Anmeldung dann
  in der Oberfläche einrichten. `install.sh` richtet das Konto bei der Installation ein
  ([Dokument 3](03-installation-lagerfuchs.md)).
- **Notfall:** anmelden, wenn Entra, ein vorgeschalteter Proxy oder das AD gestört sind – oder wenn
  eine falsche Anmeldekonfiguration alle ausgesperrt hat.

### Einrichten

Das Konto existiert erst, wenn ein Passwort gesetzt wurde. Zwei Wege:

```bash
# auf dem Server – auch wenn sich niemand mehr anmelden kann
docker compose exec backend python -m app.cli local-admin            # Name "admin"
docker compose exec backend python -m app.cli local-admin root       # eigener Name
```

oder als Administrator unter *Einstellungen → Anmeldung → Lokaler Administrator*.
Deaktivieren: dort „Deaktivieren“ oder `python -m app.cli local-admin-disable`.

### Anmelden

Mit Benutzername und Passwort auf der normalen Anmeldeseite. Ist nur die Microsoft-Anmeldung
aktiv, steht das Formular hinter dem unauffälligen Link **„Lokale Anmeldung (Administration)“** –
reguläre Benutzer sehen weiterhin nur „Mit Microsoft anmelden“.

Der Name des lokalen Kontos wird **immer lokal** geprüft und nie ans Verzeichnis weitergegeben.
Er darf deshalb nicht wie ein Konto im AD heißen.

### Schutz

| Maßnahme | Umsetzung |
|----------|-----------|
| Passwort | mindestens 14 Zeichen; gespeichert wird nur ein scrypt-Hash, nie das Passwort |
| Fehlversuche | nach 5 falschen Eingaben 15 Minuten gesperrt (zusätzlich zum Limit am Proxy). Ein Administrator hebt die Sperre auf, indem er das Passwort neu setzt. |
| Netze | *Einstellungen → System*: Anmeldung nur aus bestimmten Netzen, z. B. dem Admin-Netz (`LOCAL_ADMIN_NETWORKS`). Empfohlen, sobald Lagerfuchs von außen erreichbar ist (direkt oder z. B. über den Microsoft-Entra-Anwendungsproxy). |
| Nachvollziehbarkeit | Jede Anmeldung mit dem Konto und jede Änderung daran steht im Audit-Log; in der Sitzungsliste ist es als „Lokales Konto“ erkennbar. |
| Abschaltbar | Ohne gesetztes Passwort gibt es keine lokale Anmeldung. |

Empfehlungen für den Betrieb:

- Das Passwort gehört in den Passwort-Tresor des Teams, nicht in den Alltag. Für die tägliche
  Arbeit nutzen auch Administratoren ihr persönliches Konto – so bleibt im Audit-Log erkennbar,
  wer etwas getan hat.
- Die Anmeldung auf interne Netze beschränken. **Hinweis:** Hinter dem Microsoft-Entra-
  Anwendungsproxy gelten dessen Vorauthentifizierung und die Gerätepflicht von Entra auch für dieses
  Konto, solange der Zugriff über den Proxy läuft; aus dem internen Netz ist es direkt erreichbar.
- Nach einem Notfalleinsatz das Passwort ändern.
