# DM-5 module configuration screens

**Status** Design for owner approval. The baseline is DM-4 offline freeze
`a15cdcf`, qualified implementation `8ed77a5`. The initial screen scope
is offline fixtures and existing authorized reads. The [typed field inventory](DM5_TYPED_FIELD_INVENTORY.md)
and [authority integration plan](DM5_AUTHORITY_INTEGRATION_PLAN.md) define
what each screen can safely offer.

## Workspace and interaction

Add a Modules view to the management workspace. Let the operator select
the scope and then the authorized module. Account, portfolio, firm and
system scopes remain separate. The selected account is a server-owned
opaque handle from the registry. A missing or unauthorized scope results
in no projection. A module with no approved reader shows “Unavailable”
with the reason. Monitoring retains its separate read-only dashboard.

```text
Modules   Account [authorized alias]   Scope [Account]
Accounts and grants | Risk Authority | Guardian | SHIVA | RulesWatcher
Data Factory | Night Backtester | Notifications

Risk Authority                  Approved module projection required
Settings       Version evidence       Audit
Account limit       Unavailable
Portfolio limit     Unavailable
Currency            Unavailable
[Review proposal]  Available when a typed authority contract is enabled
```

Module detail separates **Settings**, **Version evidence** and **Audit**.
Settings use explicit allowlisted fields, typed controls, units and scope.
Show configured values, source and availability. Display freshness,
compatibility, conflicts and unsafe preconditions next to the relevant
setting. Missing values do not acquire defaults unless the owning contract
provides them. Fixture values and authority observations have distinct
labels. A future proposal shows exact changed fields, expected version,
scope and impact before submission. Approval and application are separate
actions. With no route, omit the mutation control and explain the gate.

| Screen | Proposed panels and meaningful states |
|---|---|
| Multi-Account Manager | Immutable identity, account profile and strategy/instrument grants. Reuse DM-4 directory and revision navigation. Show current runtime admission separately. |
| Risk Authority | Account and portfolio limit comparison, currency and rule revision. Show authorized redacted headroom separately from proposed values. |
| Guardian | Scope, evidence-age and threshold policy, allowed protective kinds and freshness. Show holds as observations. Never offer a browser action to clear a latch or reroute protection. |
| SHIVA | Account and credential purpose, sanctioned execution-adapter or simulator identity when available, and redacted readiness. Intent, reservation and execution state are operational observations. |
| RulesWatcher | Source scope and revision, collection and extraction budget, latest observation, freshness, and independently reviewed rule proposal. Show automatic/manual/hybrid only from authorized policy evidence. |
| Data Factory | Version lineage, manifest and coverage, instrument/sessions. Distinguish missing range from unavailable projection. No path-entry, activation or downloads. |
| Night Backtester | Authorized dataset and strategy provenance, job limits, and observed job status. No job dispatch, provider switching or checkpoint edits in DM-5. |
| Notifications | Routing policy, priorities, category overrides, quiet hours and masked recipient metadata. Delivery attempt status is read-only. No test send, retry or provider setup until approved. |
| Other inventory surfaces | BRAHMA coordination and VISHNU research provenance use read-only source-backed cards if authorized. Prop Firm Simulator stays separately gated. Existing dashboard and System Launcher get no management control changes. |

Use semantic forms, explicit labels and field errors, focus on the first
validation error, a keyboard-operable module selector and a single-column
narrow layout. Current, desired and applied values are labeled separately.
Outcome states distinguish rejected, unavailable, stale, unknown and
confirmed. A conflict reloads current data for review. Unknown outcome
permits original-receipt lookup only. Never change execution eligibility
from a browser setting or from successful module configuration application.
