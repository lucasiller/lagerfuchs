# 5 · LDAP / LDAPS-Anbindung an Active Directory

Lagerfuchs kennt – abgesehen vom optionalen lokalen Administrator
([Dokument 11, Abschnitt 11.5](11-berechtigungen-einstellungen-ptouch.md)) – keine lokalen
Benutzer. Anmeldung und Rollen kommen vollständig aus dem Verzeichnisdienst. Implementierung: [backend/app/infrastructure/ldap/client.py](../backend/app/infrastructure/ldap/client.py),
Rollenermittlung: [backend/app/application/auth.py](../backend/app/application/auth.py).

## 5.1 Ablauf einer Anmeldung

```mermaid
sequenceDiagram
    participant U as Browser
    participant B as Backend
    participant AD as Active Directory
    U->>B: POST /auth/login (Benutzer, Passwort) über HTTPS
    B->>AD: Bind mit Dienstkonto (LDAPS)
    B->>AD: Suche Benutzer (LDAP_USER_FILTER)
    AD-->>B: DN, Anzeigename, E-Mail
    B->>AD: Bind mit Benutzer-DN + Passwort
    AD-->>B: Erfolg / Fehler
    B->>AD: Suche Gruppen (LDAP_GROUP_FILTER)
    AD-->>B: Gruppen-DNs
    B-->>U: Sitzungs-Cookie; Rolle = höchste zutreffende Gruppe
```

- Benutzer ohne eine der drei Lagerfuchs-Gruppen werden abgewiesen (HTTP 403).
- Deaktivierte AD-Konten werden bereits durch den Benutzerfilter ausgeschlossen.
- Leere Passwörter werden vor dem Bind abgelehnt (sonst droht ein anonymer Bind).
- Eingaben werden für LDAP-Filter maskiert (Schutz vor LDAP-Injection).

## 5.2 Vorbereitung im Active Directory

1. **Dienstkonto** anlegen, z. B. `svc-lagerfuchs`: normales Domänenbenutzerkonto ohne besondere
   Rechte (Lesen des Verzeichnisses genügt), Kennwort läuft nicht ab, interaktive Anmeldung per GPO
   verweigern.
2. **Drei Sicherheitsgruppen** anlegen und Mitglieder zuweisen:

| AD-Gruppe | Lagerfuchs-Rolle |
|-----------|----------------|
| `Lagerfuchs-Admins` | Administrator |
| `Lagerfuchs-Lagerverwalter` | Lagerverwalter |
| `Lagerfuchs-Leser` | Leser |

3. **CA-Zertifikat** der Zertifizierungsstelle, die die LDAPS-Zertifikate der Domain Controller
   ausgestellt hat, als PEM-Datei exportieren. Auf einem Windows-Rechner der Domäne:

```powershell
certutil -ca.cert ca.cer
certutil -encode ca.cer ca.crt
```

   Die Datei `ca.crt` auf den Server nach `/opt/lagerfuchs/certs/ca/ca.crt` kopieren (bei
   mehrstufiger PKI Root- und Zwischenzertifikat in dieselbe Datei). Das Verzeichnis ist im
   Backend-Container unter `/certs` eingebunden.

## 5.3 Konfiguration (`.env`)

```dotenv
LDAP_URI=ldaps://dc01.example.org:636,ldaps://dc02.example.org:636
LDAP_USE_STARTTLS=false
LDAP_TLS_VERIFY=true
LDAP_CA_CERT_FILE=/certs/ca.crt
LDAP_BIND_DN=CN=svc-lagerfuchs,OU=Service Accounts,DC=example,DC=org
LDAP_BIND_PASSWORD=<kennwort-des-dienstkontos>
LDAP_USER_BASE_DN=DC=example,DC=org
LDAP_USER_FILTER=(&(objectCategory=person)(objectClass=user)(sAMAccountName={username})(!(userAccountControl:1.2.840.113556.1.4.803:=2)))
LDAP_GROUP_BASE_DN=DC=example,DC=org
LDAP_GROUP_FILTER=(&(objectClass=group)(member:1.2.840.113556.1.4.1941:={user_dn}))
LDAP_ATTR_DISPLAY_NAME=displayName
LDAP_ATTR_MAIL=mail
LDAP_GROUP_ADMIN=CN=Lagerfuchs-Admins,OU=Groups,DC=example,DC=org
LDAP_GROUP_MANAGER=CN=Lagerfuchs-Lagerverwalter,OU=Groups,DC=example,DC=org
LDAP_GROUP_READER=CN=Lagerfuchs-Leser,OU=Groups,DC=example,DC=org
```

Erläuterungen:

| Einstellung | Bedeutung |
|-------------|-----------|
| `LDAP_URI` | Ein oder mehrere Domain Controller, kommagetrennt (der erste erreichbare wird verwendet). Der Hostname muss im Zertifikat des DC stehen – keine IP-Adressen verwenden. |
| `LDAP_USER_FILTER` | `{username}` wird durch die Eingabe ersetzt. Der Zusatz `userAccountControl…:=2` schließt deaktivierte Konten aus. |
| `LDAP_GROUP_FILTER` | `{user_dn}` wird durch den DN des Benutzers ersetzt. Die OID `1.2.840.113556.1.4.1941` löst **verschachtelte Gruppen** auf. Ohne Verschachtelung genügt `(&(objectClass=group)(member={user_dn}))`. |
| `LDAP_USE_STARTTLS` | Alternative zu LDAPS: `ldap://…:389` mit StartTLS. |
| `LDAP_TLS_VERIFY` | Muss in Produktion `true` sein; das Backend startet sonst nicht. |

In Produktion verweigert das Backend den Start, wenn weder LDAPS noch StartTLS konfiguriert ist.

## 5.4 Anbindung prüfen

Am einfachsten in der Oberfläche: *Einstellungen → Anmeldung → Verbindung testen*
([Dokument 11, Abschnitt 11.4](11-berechtigungen-einstellungen-ptouch.md)). Dort lassen sich alle Werte aus 5.3
auch ändern, ohne die `.env` anzufassen. Auf der Kommandozeile:

```bash
# 1. Netzwerk und Zertifikat (vom Docker-Host)
openssl s_client -connect dc01.example.org:636 -CAfile certs/ca/ca.crt -verify_return_error </dev/null | grep -E "Verify|subject="

# 2. Gesamter Ablauf aus dem Backend-Container (fragt das Passwort verdeckt ab)
docker compose exec backend python -m app.cli ldap-test <benutzername>
```

Der zweite Befehl zeigt DN, gefundene Gruppen und die daraus ermittelte Rolle.

## 5.5 Fehlersuche

| Symptom | Ursache / Abhilfe |
|---------|-------------------|
| „Verzeichnisdienst nicht erreichbar“ (503) | Firewall 636/tcp, DNS-Auflösung des DC im Container, Dienstkonto gesperrt oder Passwort falsch. Details: `docker compose logs backend` |
| `certificate verify failed` im Log | Falsche oder unvollständige CA-Datei; Hostname in `LDAP_URI` passt nicht zum Zertifikat des DC |
| „Benutzername oder Passwort ist falsch“ trotz korrekter Daten | `LDAP_USER_BASE_DN` zu eng, Konto deaktiviert, Anmeldung mit UPN statt sAMAccountName |
| „Keine Lagerfuchs-Rolle hinterlegt“ (403) | Benutzer in keiner der drei Gruppen; Gruppen-DN in der `.env` stimmt nicht exakt; `LDAP_GROUP_BASE_DN` zu eng |
| Anmeldung dauert lange | Erster Server in `LDAP_URI` nicht erreichbar – Reihenfolge anpassen |
| 429 bei der Anmeldung | Rate-Limit des Proxys (10 Versuche/Minute je IP) – kurz warten |

## 5.6 Entwicklungsumgebung

In der Entwicklungsumgebung ([Dokument 3, Abschnitt 3.10](03-installation-lagerfuchs.md)) steht
meist kein AD zur Verfügung, daher startet `compose.dev.yaml` einen OpenLDAP-Container mit
Testbenutzern ([dev/ldap/bootstrap.ldif](../dev/ldap/bootstrap.ldif)). Der Code-Pfad ist derselbe;
nur Filter und Attributnamen in der `.env` unterscheiden sich (`uid` statt `sAMAccountName`,
`groupOfNames` statt `group`).

Ist ein AD erreichbar (im Netz der Organisation oder per VPN), kann auch eine Testinstallation
direkt dagegen geprüft werden: die AD-Werte aus 5.3 in der Oberfläche oder in der `.env` eintragen
und `docker compose up -d`. So lässt sich die Anbindung vor dem Echtbetrieb vollständig verifizieren.

Weiter mit [6 · Betrieb](06-betrieb.md).
