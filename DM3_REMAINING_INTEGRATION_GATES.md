# DM-3 remaining integration and acceptance gates

- Final independent DM-3 offline review is the current gate. See the [DM3-R06 correction](DM3_CREDENTIAL_RESERVATION_CORRECTION_REPORT.md), [approved ADR](DM3_CREDENTIAL_OPERATION_CORRELATION_ADR.md) and [restart qualification](DM3_DURABLE_RECOVERY_QUALIFICATION_REPORT.md).
- Ambiguous legacy and partial credential effects stay held when authoritative evidence is absent. Qualify native provider evidence and durable production protection authorities before operational recovery.
- Qualify configuration recovery with authority evidence that survives restart. A process exit after shared configuration reconciliation and before the management receipt completes can leave a conservative hold. Durable credential receipt completion across the corresponding interruption has offline evidence.
- Qualify trusted principal provisioning, TLS asset rotation, browser trust and cookie isolation, deployment ACL and identity isolation, and the production server.
- Historical configuration projection, filtered collection reads and rollback preparation remain unavailable pending an approved shared boundary.
- Production application delegates, native credential providers, actual financial policy, active-store migration and release integration require separate authorizations.
