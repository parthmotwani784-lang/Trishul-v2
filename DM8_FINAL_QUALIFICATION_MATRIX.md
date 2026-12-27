# DM-8 final offline qualification matrix

**Scope** Windows synthetic offline use at the [DM-7 freeze](DM7_OFFLINE_FREEZE_RECORD.md).
DM-8 reuses the frozen product across all layers. The tracked delta adds
qualification fixtures, browser checks and documentation. The audit
traced the existing source authority at each boundary, and the
qualification exercised the cases listed below.

| Phase and owner boundary | Source path or existing contract | Exercised offline and observed outcome |
|---|---|---|
| DM-1 credential lifecycle | `credentials/correlation.py`, `credentials/synthetic.py`, and provider and metadata interfaces | Inherited handover and retirement matrices preserve the original on unresolved or negative evidence. Reserved provider destinations stay unique. Unified HTTPS verified a scoped synthetic reference and redacted its value. Provider acknowledgement loss stayed held after reopen, with one provider write and no recovery replay. |
| DM-2 configuration authority | `configuration/store.py`, `lifecycle.py`, typed configuration and application confirmation contracts | Inherited approval, stale revision, competing writer, migration rollback, immutable history and unknown application cases passed. The unified workflow associated the exact credential and applied version 1. Chromium created desired version 2 and verified applied version 1 survives reload, with execution disabled. |
| DM-3 auth, HTTPS and original receipts | `management_api/{http,tls,sessions,commands,receipts}.py` | Existing request admission, sender scope, cookie, epoch, CSRF, replay and durable recovery cases passed. Unified tests withdrew a live principal's grants and verified both the prior and renewed sessions could no longer read the protected surfaces. Monitoring rejected mutation. |
| DM-4 account registry and onboarding | `management_ui/registry.py`, `registry_routes.py`, and `client.py` | Nine-step Chromium flow on the unified host registered an account, saved a draft, verified and associated a credential, applied an approved version, revised alias/configuration, and reloaded. Leading zeroes, per-owner isolation, duplicate rejection, grant separation, stale version, and registration recovery cases passed. |
| DM-5 scoped module workspace | `management_ui/{module_routes,modules,module_client}.py` | Existing catalog tests and Chromium covered scoped module navigation, typed pure previews and MAM account version/audit. The integrated browser exercised RulesWatcher budget preview and returned to the original account state. No preview was persisted. |
| DM-6 owning RulesWatcher delegate | `configuration/{module_store,ruleswatcher_delegate}.py`, `ruleswatcher/store.py`, and `management_ui/delegate_routes.py` | Unified HTTPS rejected proposal-owner self-review, accepted separate approval and applied one disabled source. A lost acknowledgement after owning registration committed was recovered by exact lookup on reopen. Budget writes stayed unavailable. Inherited migration, expiry, concurrency and process-exit cases passed. |
| DM-7 Launcher and read-only renderer | `management_ui/unified.py`, `offline/{startup,launcher_fixture}.py`, `dashboard/{service,terminal}.py` | Unified browser showed the scoped monitor, diagnostics and private inert child start/stop. Original owner recovery restored a stop receipt after acknowledgement loss and reopen. Cross-actor recovery was denied. The persistent file, process-exit lock, stale generation and no-adoption baselines passed. |
| Cross-module failure | `tests/integration/management_ui/test_dm8_consolidated.py` | Credential, RulesWatcher and Launcher acknowledgements were lost in the same workspace. On reopen the Launcher and RulesWatcher operations resolved from their own evidence. The credential remained unknown and blocked another write. Independent historical account configuration recovery and protection behavior are covered by the inherited suites. |
| Packaging and scope | Source and actual installed wheel with CPython 3.14.11 | Compare exact DM-7 passing case IDs, verify hashed dependencies and wheel provenance, run strict mypy and Ruff, and capture actual installed Chromium evidence. See the [qualification report](DM8_OFFLINE_QUALIFICATION_REPORT.md). |

## Current operational gates

- **Credentials and protection.** Qualify native provider custody,
  authoritative across-restart outcomes, provider and identity binding,
  independent positive handover and protection evidence, interrupted
  retirement reconciliation and operator procedures. Ambiguous legacy
  operations remain held. See the [DM-3 integration gates](DM3_REMAINING_INTEGRATION_GATES.md).
- **Configuration and registry.** Qualify production enrollment,
  principals and scope provisioning, fixture-to-runtime identity mapping,
  production writers, persistent application authority, equivalent-version
  migration and rollback, and physical storage durability. Account
  lifecycle, wider editable fields, advanced history and historical
  rollback remain gated. An uncertain original stays held when no matching
  authority evidence survives. See [DM-4 remaining capabilities](DM4_REMAINING_CAPABILITIES.md).
- **Module authorities.** Only one disabled synthetic RulesWatcher
  source registration path is qualified to write. Budget persistence,
  real source publication, workers, fetching, scheduling and other
  writers remain gated. MAM runtime mappings, Risk Authority and Guardian
  policy/eligibility, SHIVA evidence adapters, Data Factory catalog
  activation, Night Backtester scheduling, notification delivery, BRAHMA
  feed activation, VISHNU handover/strategy assignment and simulator
  controls need their owning authority. See the
  [remaining delegate matrix](DM6_REMAINING_DELEGATE_MATRIX.md).
- **Execution and shutdown.** Phase 7.7 admission and final-dispatch fencing,
  Guardian protective lease and obligation continuity, and SHIVA
  reconciliation need coordinated evidence. Pause, resume, disable,
  archive, protected shutdown, failover adoption, automated restart,
  broker connectivity and runtime activation remain gated. The Launcher
  controls only the approved inert process and leaves uncertain instances
  held rather than adopting a process from metadata.
- **Deployment and evidence.** Operational hosting, TLS trust provisioning
  and rotation, OS permissions and process containment, Linux qualification,
  resource budgets, backup/restore and power-loss behavior, active database
  migration and mixed-version recovery remain pending. Integrated runtime
  latency, financial safety and capacity need separate qualification.
  Offline browser evidence uses a disposable fixture certificate.

This matrix supports final independent offline qualification. Production
readiness and release authorization are separate gates.
