# 9 · Betrieb auf einer Azure-VM mit Anmeldung über Microsoft Entra ID

Lagerfuchs kann statt auf einem eigenen Server auch auf einer virtuellen Maschine in Azure laufen.
Die Anmeldung erfolgt dann über **Microsoft Entra ID**; der Zugriff lässt sich dort per
**Conditional Access auf verwaltete Geräte** der Organisation beschränken. Die Entra-Anmeldung
(9.2, 9.3) funktioniert genauso auf einem eigenen Server.

> **Abgrenzung:** Das ist eine zusätzliche Betriebsart. Der Betrieb auf einem eigenen Server mit
> LDAP ([Dokumente 3](03-installation-lagerfuchs.md) und [5](05-ldap-active-directory.md)) bleibt
> unverändert möglich; welche Anmeldung gilt, bestimmt allein `AUTH_MODE` (bzw. die Einstellung in
> der Oberfläche). Ob Bestandsdaten und Benutzernamen in Azure liegen dürfen, ist vorab mit
> Datenschutz und IT-Sicherheit der eigenen Organisation zu klären.

> **Stand der Prüfung:** Die Entra-Anmeldung ist mit automatischen Tests gegen eine Attrappe des
> Microsoft-Dienstes geprüft, **nicht** gegen einen echten Mandanten. Die Azure-Vorlage
> (`main.bicep`) wurde geschrieben, aber noch nicht ausgerollt. Der erste echte Durchlauf sollte
> deshalb in einer Test-Ressourcengruppe erfolgen.

## 9.1 Überblick

```mermaid
flowchart LR
    D[Verwaltetes Gerät<br/>Browser / Web-App] -- "1 · HTTPS 443" --> P
    D -- "2 · Anmeldung, MFA,<br/>Geräteprüfung" --> E[Microsoft Entra ID<br/>Conditional Access]
    subgraph Azure-VM
        P[proxy] --> F[frontend]
        P --> A[backend]
        A --> DB[(db)]
    end
    A -- "3 · Code gegen ID-Token" --> E
```

1. Der Benutzer öffnet Lagerfuchs und wählt „Mit Microsoft anmelden“.
2. Entra prüft Konto, MFA und die Conditional-Access-Richtlinie (z. B. „nur konforme Geräte“).
3. Das Backend löst den einmaligen Code ein, prüft das ID-Token (Signatur, Aussteller, Empfänger,
   Nonce) und ermittelt die Rolle aus den **App-Rollen** des Kontos.

Das Client-Secret verlässt das Backend nicht. Im Browser liegt nur das Lagerfuchs-eigene
Sitzungs-Cookie; die Sitzung selbst verwaltet der Server (siehe [Dokument 10](10-sicherheit.md)).

| `AUTH_MODE` | Anmeldeseite | Einsatz |
|-------------|--------------|---------|
| `ldap` | Benutzername und Passwort (Active Directory) | eigener Server im Netz der Organisation |
| `entra` | „Mit Microsoft anmelden“ | Azure, oder eigener Server ohne AD |
| `both` | beides | Übergang, oder eigener Server mit Entra als bequemerer Anmeldung |
| `local` | nur lokaler Administrator | Ersteinrichtung, bevor AD- oder Entra-Werte vorliegen – Standard nach `install.sh` ([Dokument 3, Abschnitt 3.5](03-installation-lagerfuchs.md)) |

Von einer Azure-VM aus ist das interne Active Directory per LDAPS nur erreichbar, wenn eine
Netzkopplung (VPN/ExpressRoute) besteht. Ohne sie ist `entra` die passende Einstellung.

## 9.2 App-Registrierung in Entra ID

Durchzuführen von jemandem mit der Rolle *Anwendungsadministrator* (Entra Admin Center →
*Identität → Anwendungen*).

1. **App-Registrierungen → Neue Registrierung**
   - Name: `Lagerfuchs`
   - Kontotypen: *Nur Konten in diesem Organisationsverzeichnis*
   - Umleitungs-URI: Plattform **Web**, `https://<FQDN>/api/v1/auth/entra/callback`
2. **Übersicht:** *Anwendungs-ID (Client)* und *Verzeichnis-ID (Mandant)* notieren.
3. **Zertifikate & Geheimnisse → Neuer geheimer Clientschlüssel:** Wert sofort notieren (wird nur
   einmal angezeigt). Ablaufdatum in den Betriebskalender eintragen.
4. **App-Rollen → App-Rolle erstellen**, dreimal (zulässige Mitgliedstypen: *Benutzer/Gruppen*):

| Anzeigename | Wert | Lagerfuchs-Rolle |
|-------------|------|----------------|
| Administrator | `Lagerfuchs.Admin` | Administrator |
| Lagerverwalter | `Lagerfuchs.Manager` | Lagerverwalter |
| Leser | `Lagerfuchs.Reader` | Leser |

5. **Unternehmensanwendungen → Lagerfuchs → Eigenschaften:** *Zuweisung erforderlich* = **Ja**.
   Damit können sich nur ausdrücklich zugewiesene Personen anmelden.
6. **Unternehmensanwendungen → Lagerfuchs → Benutzer und Gruppen → Hinzufügen:** Gruppen (oder
   einzelne Benutzer) auswählen und je eine der drei Rollen zuweisen.
7. **API-Berechtigungen:** Es genügen die delegierten Standardberechtigungen `openid`, `profile`,
   `email` (Microsoft Graph). Weitere Berechtigungen werden nicht benötigt.

**Warum App-Rollen statt Gruppen?** Die Rollen stehen direkt im ID-Token, unabhängig von der Zahl
der Gruppenmitgliedschaften eines Benutzers. Wer lieber Gruppen verwendet, aktiviert unter
*Tokenkonfiguration → Gruppenanspruch hinzufügen* die Sicherheitsgruppen und trägt deren
Objekt-IDs in `ENTRA_GROUP_ADMIN`, `ENTRA_GROUP_MANAGER`, `ENTRA_GROUP_READER` ein. Bei Benutzern
mit sehr vielen Gruppen liefert Entra die Gruppen allerdings nicht mehr im Token.

## 9.3 Zugriff nur von verwalteten Geräten (Conditional Access)

Die Gerätebeschränkung wird **in Entra** eingerichtet, nicht in Lagerfuchs – so kann sie nicht
umgangen werden, und sie folgt denselben Regeln wie andere Dienste der Organisation.
Voraussetzungen: Entra ID P1 (oder höher) und Geräte, die in Intune als konform geführt werden
oder hybrid in Entra eingebunden sind.

Entra Admin Center → *Schutz → Bedingter Zugriff → Neue Richtlinie*:

| Einstellung | Wert |
|-------------|------|
| Benutzer | die Lagerfuchs-Gruppen (Notfallkonten ausschließen) |
| Zielressourcen | Cloud-App **Lagerfuchs** |
| Bedingungen | nach Bedarf, z. B. Geräteplattformen |
| Gewähren | *Zugriff gewähren* mit **„Markieren des Geräts als konform erforderlich“** und/oder **„Hybrid in Microsoft Entra eingebundenes Gerät erforderlich“**, dazu MFA |
| Sitzung | optional: Anmeldehäufigkeit, z. B. 8 Stunden |

Empfohlenes Vorgehen: Richtlinie zunächst im Modus *Nur Bericht* aktivieren, die
Anmeldeprotokolle prüfen, dann scharf schalten.

Wichtig zu wissen:

- Die Prüfung findet **bei der Anmeldung** statt. Danach gilt die Lagerfuchs-Sitzung bis zu
  Inaktivität oder Höchstdauer (`SESSION_IDLE_MINUTES`, `SESSION_MAX_HOURS`); Administratoren können
  sie jederzeit widerrufen. Für strengere Anforderungen die Höchstdauer verkürzen.
- Lehnt Entra die Anmeldung ab (privates Gerät), zeigt Microsoft die Begründung an; Lagerfuchs
  meldet danach „Die Microsoft-Anmeldung wurde abgebrochen oder abgelehnt“.
- Auf Handys und Tablets funktioniert die Web-App (Dokument 8) nur, wenn auch diese Geräte
  verwaltet und konform sind.
- Zusätzlicher Schutz auf Netzebene: Die Azure-Firewallregeln (9.4) lassen sich auf die
  Internet-Ausgangsadressen der eigenen Organisation beschränken.

## 9.4 Azure-VM bereitstellen

Vorlage: [deploy/azure/main.bicep](../deploy/azure/main.bicep) – Ubuntu Server 24.04 LTS,
Anmeldung nur per SSH-Schlüssel, Trusted Launch, statische öffentliche IP mit DNS-Namen,
Netzwerksicherheitsgruppe für 443/80 (Web) und 22 (Administration).

```bash
ssh-keygen -t ed25519 -C "lagerfuchs-azure" -f ~/.ssh/lagerfuchs_azure

az login
az group create --name rg-lagerfuchs --location germanywestcentral

# Werte in deploy/azure/main.bicepparam anpassen (SSH-Schlüssel, DNS-Name, erlaubte Netze)
az deployment group create --resource-group rg-lagerfuchs \
  --template-file deploy/azure/main.bicep --parameters deploy/azure/main.bicepparam \
  --query properties.outputs
```

Die Ausgabe nennt FQDN, IP-Adresse und das SSH-Ziel.

| Parameter | Bedeutung |
|-----------|-----------|
| `vmSize` | `Standard_B2ms` (2 vCPU, 8 GB) empfohlen; `Standard_B2s` (4 GB) als Minimum |
| `dnsLabel` | ergibt `<dnsLabel>.<region>.cloudapp.azure.com` |
| `allowedWebCidrs` | wer die Oberfläche erreicht – möglichst nur die Ausgangsadressen der eigenen Organisation |
| `allowedSshCidrs` | wer per SSH administrieren darf |

Soll Lagerfuchs unter einem eigenen Namen erreichbar sein (z. B. `lagerfuchs.example.org`), einen
CNAME-Eintrag auf den Azure-FQDN anlegen lassen und diesen Namen als `SERVER_NAME` verwenden.

## 9.5 Zertifikat

Der Proxy erwartet `certs/server/server.crt` (mit Kette) und `certs/server/server.key`. Die
Installation (9.6) legt zunächst ein selbst signiertes Zertifikat an, sofern nicht gleich ein
eigenes übergeben wird; beide Varianten unten ersetzen es.

**Variante A – Zertifikat der eigenen PKI oder einer kommerziellen Zertifizierungsstelle**
(empfohlen bei eigenem DNS-Namen): Schlüssel und Zertifikatsanforderung erzeugen, einreichen und
das ausgestellte Zertifikat mit `install.sh --cert … --key …` übernehmen
([Dokument 3, Abschnitt 3.4](03-installation-lagerfuchs.md)):

```bash
openssl req -new -newkey rsa:2048 -nodes -keyout lagerfuchs.key -out lagerfuchs.csr \
  -subj "/CN=<FQDN>" -addext "subjectAltName=DNS:<FQDN>"
```

**Variante B – Let's Encrypt** (setzt voraus, dass Port 80 aus dem Internet erreichbar ist, also
`allowedWebCidrs` für Port 80 offen; die Nutzungsbedingungen von Let's Encrypt sind zu akzeptieren):

```bash
sudo apt-get -y install certbot
cd /opt/lagerfuchs && sudo docker compose stop proxy   # Port 80 kurz freigeben
sudo certbot certonly --standalone -d <FQDN> -m <kontakt@example.org>
sudo bash install.sh --cert /etc/letsencrypt/live/<FQDN>/fullchain.pem \
  --key /etc/letsencrypt/live/<FQDN>/privkey.pem --no-backup
```

`install.sh` übernimmt das Zertifikat und startet den Proxy wieder.

Die Zertifikate gelten 90 Tage; die Erneuerung (dieselben Schritte mit `certbot renew`) sollte
als monatlicher Timer eingerichtet werden.

## 9.6 Anwendung installieren und Entra einrichten

Per SSH auf der VM anmelden (`ssh -i ~/.ssh/lagerfuchs_azure lagerfuchs@<FQDN>`), optional den
Server wie in [Dokument 2](02-server-grundkonfiguration.md) härten und Lagerfuchs installieren:

```bash
curl -fsSL https://raw.githubusercontent.com/lucasiller/lagerfuchs/main/install.sh \
  | sudo bash -s -- --server-name <FQDN>
```

Das Skript erzeugt alle Passwörter, stellt ein Zertifikat bereit (eigenes über `--cert/--key`,
sonst zunächst selbst signiert – danach wie in 9.5 ersetzen) und richtet den lokalen
Administrator ein. Einzelheiten und Updates: [Dokument 3](03-installation-lagerfuchs.md).

Entra dann entweder als Administrator in der Oberfläche unter *Einstellungen → Anmeldung*
eintragen und testen ([Dokument 11, Abschnitt 11.4](11-berechtigungen-einstellungen-ptouch.md))
oder in `/opt/lagerfuchs/.env`:

```dotenv
AUTH_MODE=entra
ENTRA_TENANT_ID=<Verzeichnis-ID>
ENTRA_CLIENT_ID=<Anwendungs-ID>
ENTRA_CLIENT_SECRET=<geheimer Clientschlüssel>
```

und mit `cd /opt/lagerfuchs && sudo docker compose up -d` übernehmen. Die LDAP-Zeilen können bei
`AUTH_MODE=entra` entfallen. Die Umleitungs-URI ergibt sich aus `SERVER_NAME`; sie muss exakt mit
der in der App-Registrierung übereinstimmen.

Bestehende Daten übernehmen: mit `backup.sh` und `restore.sh` wie in
[Dokument 6, Abschnitt 6.2](06-betrieb.md). Benutzernamen in Historie und Audit-Trail sind dann gemischt
(alte AD-Anmeldenamen, neue Entra-Anmeldenamen in der Form `name@domäne`).

## 9.7 Abnahme

- [ ] `https://<FQDN>/api/v1/health/ready` liefert `{"status":"ok",…}`
- [ ] Anmeldeseite zeigt „Mit Microsoft anmelden“
- [ ] Anmeldung von einem verwalteten Gerät gelingt; Rolle entspricht der Zuweisung
- [ ] Anmeldung von einem privaten Gerät wird von Entra abgelehnt
- [ ] Konto ohne Zuweisung wird abgelehnt
- [ ] Anmeldeprotokoll in Entra zeigt die angewendete Conditional-Access-Richtlinie
- [ ] Buchung erscheint mit dem Entra-Anmeldenamen in Historie und Audit-Log
- [ ] Backup-Timer aktiv, Sicherung liegt außerhalb der VM (siehe 9.8)

## 9.8 Betrieb in Azure

| Thema | Umsetzung |
|-------|-----------|
| Backup der Daten | `scripts/backup.sh` per Timer, den `install.sh` einrichtet (Dokument 6). `/var/backups/lagerfuchs` zusätzlich aus der VM heraus sichern, z. B. in ein Azure-Storage-Konto |
| Backup der VM | Azure Backup (Recovery-Services-Tresor) mit täglicher Richtlinie für die VM |
| Updates | Anwendung: `sudo bash /opt/lagerfuchs/install.sh` (Dokument 6); Betriebssystem: automatische Sicherheitsupdates wie in Dokument 2 |
| Überwachung | Health-Endpunkt aus Dokument 6; optional Azure Monitor (VM-Insights, Warnung bei Nichterreichbarkeit) |
| Geheimnisse | `.env` nur für den Admin-Benutzer lesbar; Client-Secret vor Ablauf erneuern. Azure Key Vault ist eine mögliche spätere Ausbaustufe |
| Kosten | VM, Disk und öffentliche IP laufen dauerhaft; Test-VMs bei Nichtgebrauch freigeben (`az vm deallocate`) |

## 9.9 Grenzen

- **Rollenentzug:** Anders als bei AD-Anmeldung kann Lagerfuchs die Rolle eines Entra-Kontos nicht
  laufend nachprüfen; ein Entzug wirkt mit Ablauf der Sitzung oder durch Widerruf.
- **Teams-Tab mit Entra-Anmeldung:** Die Microsoft-Anmeldeseite lässt sich nicht in den Teams-Tab
  einbetten. Mit `AUTH_MODE=entra` funktioniert die Anmeldung im Tab deshalb derzeit nicht; dafür
  wäre das Teams-eigene Anmeldeverfahren nachzurüsten. Im Browser und in der installierten
  Web-App funktioniert sie.
- **Abmelden** beendet die Lagerfuchs-Sitzung, nicht die Microsoft-Sitzung im Browser.
- **Rollenänderungen** in Entra wirken mit der nächsten Anmeldung.
- Die Datenbank läuft als Container auf der VM. Ein Wechsel auf *Azure Database for PostgreSQL*
  ist über `DB_HOST` vorbereitet, aber nicht getestet.
