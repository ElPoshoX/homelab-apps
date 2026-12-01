# Gatus alert status

Gatus keeps direct availability checks separate from critical Prometheus alerts. Alertmanager is the only Discord notifier; Gatus does not send alert notifications.

Each companion check queries `ALERTS{alertstate="firing",severity="critical"}` for the alert names below. `Other critical alerts` excludes every mapped name and shows the remaining cluster and infrastructure alerts.

| Gatus service | Critical alert names |
| --- | --- |
| CoreDNS | `CoreDnsLookupFailed` |
| AdGuard DNS | `AdGuardDnsLookupFailed` |
| NATS | `NatsProtocolFailed` |
| Garage S3 | `GarageS3ApiUnavailable`, `GarageS3CanaryNeverSucceeded`, `GarageS3CanaryStale`, `GarageDiskUsageCritical` |
| PostgreSQL | `PostgresDiskUsageCritical` |
| Longhorn UI | `LonghornDiskNotReady`, `LonghornVolumeFaulted`, `KubePersistentVolumeErrors`, `KubePersistentVolumeFillingUp`, `KubePersistentVolumeInodesFillingUp` |
| TrueNAS | `TrueNasBackupTaskFailed`, `TrueNasCriticalSystemAlert`, `TrueNasExporterDown`, `TrueNasPoolUnhealthy` |
| Argo CD | `ArgoApplicationDegraded` |
| Prometheus | `PrometheusBadConfig`, `PrometheusErrorSendingAlertsToAnyAlertmanager`, `PrometheusRemoteStorageFailures`, `PrometheusRemoteWriteBehind`, `PrometheusRuleFailures`, `PrometheusTargetSyncFailure` |
| Alertmanager | `AlertmanagerClusterCrashlooping`, `AlertmanagerClusterDown`, `AlertmanagerClusterFailedToSendAlerts`, `AlertmanagerConfigInconsistent`, `AlertmanagerFailedReload`, `AlertmanagerMembersInconsistent` |
| Loki | `LokiWalSamplesDiscarded` |
| Mimir | `MimirDistributorRejectingRequests` |
| Tempo | `TempoTraceFlushFailed` |

TrueNAS availability checks its protected API route and expects HTTP 401 without credentials. This verifies that the NAS API responds without storing a key in Gatus.

Gatus cannot merge Prometheus alert state into a direct availability row. If Prometheus is unavailable, companion checks fail because alert state is unknown; direct checks continue independently. Update both the service query and the aggregate exclusion when changing this mapping.
