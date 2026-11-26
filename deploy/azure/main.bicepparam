// Beispielwerte – vor dem Ausrollen anpassen.
using './main.bicep'

param vmName = 'vm-lagerfuchs'
param vmSize = 'Standard_B2ms'
param adminUsername = 'lagerfuchs'

// Inhalt der öffentlichen Schlüsseldatei, z. B. ~/.ssh/lagerfuchs_azure.pub
param adminSshPublicKey = 'ssh-ed25519 AAAA... lagerfuchs-azure'

// ergibt https://lagerfuchs-demo.germanywestcentral.cloudapp.azure.com
param dnsLabel = 'lagerfuchs-demo'

// Wer die Weboberfläche erreichen darf: am besten nur die Internet-Ausgangsadressen der eigenen Organisation
param allowedWebCidrs = [
  '203.0.113.0/24'
]

// Wer per SSH administrieren darf
param allowedSshCidrs = [
  '203.0.113.10/32'
]
