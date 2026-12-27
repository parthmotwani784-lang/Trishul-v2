# DM-4 account onboarding and management architecture

**Status** Proposed for owner design approval. The integration baseline is
the DM-3 offline freeze at `4a9cb67` and qualified source `28a9ea1`.
The first implementation target is synthetic local use.

## Boundary and ownership

The management workspace is a distinct browser surface on the management
HTTPS origin. Its account form and operation review components call a small
same-origin client for the frozen `/management/v1` API. The read-only
dashboard keeps its origin, credentials, data and refresh path. It may
offer a navigation link to the management entry point with no account or
session material in the URL. Management requests never pass through the
monitoring service. Future System Launcher supervision uses the approved
StartupLock and distinct readiness and shutdown boundaries. DM-4 proposes
no launcher control endpoint or startup changes.

```mermaid
flowchart LR
    U[Operator] --> M[Management browser workspace]
    M -->|same-origin HTTPS| A[DM-3 authentication and command boundary]
    A --> C[Configuration store and authorities]
    A --> R[Credential service and receipt journal]
    U --> D[Read-only monitoring dashboard]
    L[Future System Launcher] -. supervision .-> A
    L -. supervision .-> D
```

## Account ownership and lifecycle

Reuse `AccountIdentity` for environment, broker, server and broker account
identity. The registry assigns a separate immutable account key. Management
uses server-mapped opaque handles. The identity tuple is server-canonicalized
using catalog rules, preserves meaningful leading zeroes, and is unique
within an installation. Identity changes require re-onboarding with a new
key and separate authorization. Alias changes retain that key, its grants,
credential scope, reservations and audit history. Display alias is editable
through a future authorized revision action. The store's existing normalized
alias uniqueness rule, with an atomic commit check, is the authority. A
browser check is advisory. Concurrent duplicate submissions must not create
two accounts or transfer an alias. Archive must retain identity and audit
ownership. Alias reuse after archive requires an explicit policy decision.

Account lifecycle, permission state and configuration lifecycle are
independent. A new registry entry begins execution-disabled, and every v1
account draft sends `execution_enabled: false`. Successful synthetic
configuration application can change an applied version without enabling
execution. Pausing is a future authority command that fences new risk while
preserving independent protective authority. Resume requires a fresh account,
permission, protection and readiness evaluation and cannot override a
hold. Archive requires terminal reconciliation of obligations and retained
audit, revocation and recovery references. Editing and lifecycle commands
are gated until the owning routes and authority behavior are approved.

## Integration contract

Paths below are relative to `/management/v1`. Use the frozen route code for
the wire shape and test fixtures. The broader DM-3 design includes reserved
routes and additional planned response fields.

| User action | Available at the DM-3 freeze | DM-4 design treatment |
|---|---|---|
| Sign in and reauthenticate | Bootstrap, sessions, current session, reauthentication, logout and revoke-all | Independent management session. Capability responses are coarse; each request is still independently authorized. |
| Select an account | Fixture account scope is preprovisioned at composition; there is no account directory or enrollment route | Fixture workflow receives an authorized account context. Directory, account allocation and creation of new grants need approval. |
| Save onboarding | `POST /accounts/{a}/configurations` accepts a typed account draft for a known handle and authorized module | Display “Draft saved · Execution disabled.” Full registration is deferred. |
| Write or verify credentials | `POST /accounts/{a}/credentials`, metadata by handle and scoped verification; credential service is synthetic | Enter one allowed purpose at a time. Verification means the synthetic provider has the entry. Broker connection is unavailable. |
| Link and rotate credentials | Separate credential-reference draft DTO; staged replacement and rotation; handover and revoke with trusted fixture evidence | An account draft and a credential-reference draft are distinct types. The store has one record per account and module. No automatic association or multi-resource onboarding transaction is assumed. Until an allocation/linking contract is approved, show credential status separately. |
| Review and apply | Current configuration detail, validation request, approval request, approve or reject, application and original-evidence reconciliation | Feature actions depend on exact server state, scope and evidence. An approval authorizes a version, never an execution toggle. |
| Inspect status and holds | Current desired/applied version numbers, owner receipt by ID or by request key with account handle and kind; scoped credential receipt recovery; configuration audit by handle, capped at 50 events | Use original receipt identity; distinguish recovery from a new command. Show bounded audit or unavailable state. |
| Browse, edit or administer | Account and config collections, historical payloads, revision route, rollback preparation/execution, account pause/resume/archive, rules and strategy write paths are unavailable | Show relevant unavailable states with the owner and dependency. No local substitute or guessed API. |

[Field inventory](DM4_FIELD_INVENTORY.md) · [Screen designs](DM4_SCREEN_DESIGNS.md) ·
[Security model](DM4_SECURITY_MODEL.md) · [Implementation plan](DM4_IMPLEMENTATION_PLAN.md)
