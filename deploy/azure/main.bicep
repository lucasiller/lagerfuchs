// =============================================================================
// Lagerfuchs – Azure-VM (Ubuntu Server 24.04 LTS) mit Netzwerk und Firewall-Regeln
//
//   az group create -n rg-lagerfuchs -l germanywestcentral
//   az deployment group create -g rg-lagerfuchs -f deploy/azure/main.bicep -p deploy/azure/main.bicepparam
//
// Erzeugt: VNet/Subnetz, Netzwerksicherheitsgruppe, statische öffentliche IP mit
// DNS-Namen, Netzwerkkarte und die VM (nur SSH-Schlüssel, Trusted Launch).
// Die Anwendung wird danach auf der VM mit install.sh installiert (docs/09-azure-und-entra.md).
// =============================================================================

@description('Azure-Region, z. B. germanywestcentral (Frankfurt)')
param location string = resourceGroup().location

@description('Name der VM')
param vmName string = 'vm-lagerfuchs'

@description('Größe der VM. B2ms = 2 vCPU / 8 GB RAM (Empfehlung), B2s = 2 vCPU / 4 GB (Minimum)')
param vmSize string = 'Standard_B2ms'

@description('Administrator-Benutzer auf der VM')
param adminUsername string = 'lagerfuchs'

@description('Öffentlicher SSH-Schlüssel des Administrators (Inhalt der .pub-Datei)')
param adminSshPublicKey string

@description('Größe der Betriebssystem-Disk in GB')
@minValue(32)
param osDiskSizeGb int = 64

@description('DNS-Präfix der öffentlichen IP: <dnsLabel>.<region>.cloudapp.azure.com')
param dnsLabel string

@description('Quellnetze (CIDR), die die Weboberfläche erreichen dürfen, z. B. die Internet-Ausgangsadressen der eigenen Organisation. 0.0.0.0/0 = gesamtes Internet')
param allowedWebCidrs array

@description('Quellnetze (CIDR), die per SSH administrieren dürfen')
param allowedSshCidrs array

var tags = {
  application: 'lagerfuchs'
}

resource nsg 'Microsoft.Network/networkSecurityGroups@2023-11-01' = {
  name: 'nsg-${vmName}'
  location: location
  tags: tags
  properties: {
    securityRules: [
      {
        name: 'allow-https'
        properties: {
          priority: 100
          direction: 'Inbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourceAddressPrefixes: allowedWebCidrs
          sourcePortRange: '*'
          destinationAddressPrefix: '*'
          destinationPortRange: '443'
        }
      }
      {
        // nur für die Umleitung auf HTTPS (und ggf. die Zertifikatsausstellung)
        name: 'allow-http'
        properties: {
          priority: 110
          direction: 'Inbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourceAddressPrefixes: allowedWebCidrs
          sourcePortRange: '*'
          destinationAddressPrefix: '*'
          destinationPortRange: '80'
        }
      }
      {
        name: 'allow-ssh-admin'
        properties: {
          priority: 120
          direction: 'Inbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourceAddressPrefixes: allowedSshCidrs
          sourcePortRange: '*'
          destinationAddressPrefix: '*'
          destinationPortRange: '22'
        }
      }
    ]
  }
}

resource vnet 'Microsoft.Network/virtualNetworks@2023-11-01' = {
  name: 'vnet-${vmName}'
  location: location
  tags: tags
  properties: {
    addressSpace: {
      addressPrefixes: [
        '10.60.0.0/24'
      ]
    }
    subnets: [
      {
        name: 'snet-app'
        properties: {
          addressPrefix: '10.60.0.0/27'
          networkSecurityGroup: {
            id: nsg.id
          }
        }
      }
    ]
  }
}

resource publicIp 'Microsoft.Network/publicIPAddresses@2023-11-01' = {
  name: 'pip-${vmName}'
  location: location
  tags: tags
  sku: {
    name: 'Standard'
  }
  properties: {
    publicIPAllocationMethod: 'Static'
    dnsSettings: {
      domainNameLabel: dnsLabel
    }
  }
}

resource nic 'Microsoft.Network/networkInterfaces@2023-11-01' = {
  name: 'nic-${vmName}'
  location: location
  tags: tags
  properties: {
    ipConfigurations: [
      {
        name: 'ipconfig1'
        properties: {
          privateIPAllocationMethod: 'Dynamic'
          subnet: {
            id: vnet.properties.subnets[0].id
          }
          publicIPAddress: {
            id: publicIp.id
          }
        }
      }
    ]
  }
}

resource vm 'Microsoft.Compute/virtualMachines@2024-03-01' = {
  name: vmName
  location: location
  tags: tags
  properties: {
    hardwareProfile: {
      vmSize: vmSize
    }
    storageProfile: {
      imageReference: {
        publisher: 'Canonical'
        offer: 'ubuntu-24_04-lts'
        sku: 'server'
        version: 'latest'
      }
      osDisk: {
        name: 'osdisk-${vmName}'
        createOption: 'FromImage'
        diskSizeGB: osDiskSizeGb
        managedDisk: {
          storageAccountType: 'Premium_LRS'
        }
        deleteOption: 'Delete'
      }
    }
    osProfile: {
      computerName: vmName
      adminUsername: adminUsername
      linuxConfiguration: {
        disablePasswordAuthentication: true
        ssh: {
          publicKeys: [
            {
              path: '/home/${adminUsername}/.ssh/authorized_keys'
              keyData: adminSshPublicKey
            }
          ]
        }
      }
    }
    networkProfile: {
      networkInterfaces: [
        {
          id: nic.id
        }
      ]
    }
    securityProfile: {
      securityType: 'TrustedLaunch'
      uefiSettings: {
        secureBootEnabled: true
        vTpmEnabled: true
      }
    }
    diagnosticsProfile: {
      bootDiagnostics: {
        enabled: true
      }
    }
  }
}

output fqdn string = publicIp.properties.dnsSettings.fqdn
output publicIpAddress string = publicIp.properties.ipAddress
output sshTarget string = '${adminUsername}@${publicIp.properties.dnsSettings.fqdn}'
