targetScope = 'resourceGroup'

param location string = resourceGroup().location

@description('Leave empty to create the storage, environment, identity and registry first. Supply a versioned tag after the image is pushed.')
param workerTag string = ''

@minValue(1)
@maxValue(30)
param retentionDays int = 2

var suffix = uniqueString(resourceGroup().id)
resource store 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: 'rsdata${suffix}'
  location: location
  kind: 'StorageV2'
  sku: {
    name: 'Standard_LRS'
  }
  properties: {
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    defaultToOAuthAuthentication: true
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  name: 'default'
  parent: store
  properties: {
    deleteRetentionPolicy: {
      enabled: false
    }
  }
}

resource incoming 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'frames'
  properties: {
    publicAccess: 'None'
  }
}

resource reports 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'reports'
  properties: {
    publicAccess: 'None'
  }
}

resource lifecycle 'Microsoft.Storage/storageAccounts/managementPolicies@2023-05-01' = {
  parent: store
  name: 'default'
  properties: {
    policy: {
      rules: [
        {
          name: 'expireFrames'
          enabled: true
          type: 'Lifecycle'
          definition: {
            filters: {
              blobTypes: ['blockBlob']
              prefixMatch: ['frames/']
            }
            actions: {
              baseBlob: {
                delete: {
                  daysAfterModificationGreaterThan: retentionDays
                }
              }
            }
          }
        }
      ]
    }
  }
}

resource queueService 'Microsoft.Storage/storageAccounts/queueServices@2023-05-01' = {
  parent: store
  name: 'default'
  properties: {}
}
resource pending 'Microsoft.Storage/storageAccounts/queueServices/queues@2023-05-01' = {
  parent: queueService
  name: 'inspections'
  properties: {}
}
resource failures 'Microsoft.Storage/storageAccounts/queueServices/queues@2023-05-01' = {
  parent: queueService
  name: 'inspection-errors'
  properties: {}
}
resource principal 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'rs-batch-${suffix}'
  location: location
}
resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: 'rsv${suffix}'
  location: location
  sku: {
    name: 'Basic'
  }
  properties: {
    adminUserEnabled: false
  }
}

var readerRole = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '2a2b9908-6ea1-4ae2-8e65-a410df84e7d1')
var writerRole = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'ba92f5b4-2d11-453d-a403-e96b0029c9fe')
var queueRole = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '974c5e8b-45b9-4653-ba55-5f855dd0fb88')
var senderRole = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'c6a89b2d-59bc-44d0-9896-0f6e12d7b80a')
var pullRole = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '7f951dda-4ed3-4680-a7ca-43fe172d538d')

resource readInputs 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: incoming
  name: guid(incoming.id,principal.id,readerRole)
  properties: {
    principalType: 'ServicePrincipal'
    principalId: principal.properties.principalId
    roleDefinitionId: readerRole
  }
}
resource writeReports 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: reports
  name: guid(reports.id,principal.id,writerRole)
  properties: {
    principalType: 'ServicePrincipal'
    principalId: principal.properties.principalId
    roleDefinitionId: writerRole
  }
}
resource processQueue 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: pending
  name: guid(pending.id,principal.id,queueRole)
  properties: {
    principalType: 'ServicePrincipal'
    principalId: principal.properties.principalId
    roleDefinitionId: queueRole
  }
}
resource reportFailure 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: failures
  name: guid(failures.id,principal.id,senderRole)
  properties: {
    principalType: 'ServicePrincipal'
    principalId: principal.properties.principalId
    roleDefinitionId: senderRole
  }
}
resource pullImage 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: registry
  name: guid(registry.id,principal.id,pullRole)
  properties: {
    principalType: 'ServicePrincipal'
    principalId: principal.properties.principalId
    roleDefinitionId: pullRole
  }
}

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'rs-env-${suffix}'
  location: location
  properties: {}
}

resource worker 'Microsoft.App/jobs@2025-01-01' = if (!empty(workerTag)) {
  name: 'rs-inspection-${suffix}'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${principal.id}': {}
    }
  }
  properties: {
    environmentId: environment.id
    configuration: {
      triggerType: 'Event'
      replicaTimeout: 480
      replicaRetryLimit: 0
      registries: [
        {
          server: registry.properties.loginServer
          identity: principal.id
        }
      ]
      eventTriggerConfig: {
        parallelism: 1
        replicaCompletionCount: 1
        scale: {
          minExecutions: 0
          maxExecutions: 3
          pollingInterval: 30
          rules: [
            {
              name: 'pending'
              type: 'azure-queue'
              identity: principal.id
              metadata: {
                accountName: store.name
                queueName: pending.name
                queueLength: '1'
              }
            }
          ]
        }
      }
    }
    template: {
      containers: [
        {
          name: 'worker'
          image: '${registry.properties.loginServer}/ringscope:${workerTag}'
          args: ['worker']
          resources: {
            cpu: 2
            memory: '4Gi'
          }
          env: [
            {
              name: 'RS_ACCOUNT'
              value: store.name
            }
            {
              name: 'RS_IDENTITY'
              value: principal.properties.clientId
            }
          ]
        }
      ]
    }
  }
  dependsOn: [
    readInputs
    writeReports
    processQueue
    reportFailure
    pullImage
  ]
}
output account string = store.name
output registryName string = registry.name
output identityClientId string = principal.properties.clientId
