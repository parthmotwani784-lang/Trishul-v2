# DM-6 architecture for authoritative module delegates

**Status** Proposed for owner design approval. The input freeze is DM-5
`227ecfe` with implementation `e3b50eb`. The DM-4 freeze is `a15cdcf`.
The delivery is design only. The initial implementation proposal is offline
and synthetic, with all new module and runtime actions gated by default.

## Authority boundaries

DM-5 is the presentation and preview surface. DM-3 owns HTTPS admission,
session and CSRF checks, scoped command admission, original receipts and
held operation lanes. DM-4 supplies immutable registry identity and the
authorized account directory. DM-2 owns immutable desired and applied
configuration history. DM-1 owns credential lifecycle and original effects.
The owning module validates operational applicability and alone can attest
its effect. MAM owns eligibility and leases, Risk Authority owns admission
and reservations, Guardian owns independent holds and protective authority,
and SHIVA owns execution and reconciliation through its own port. No
management route issues orders or creates substitute proofs.

```mermaid
flowchart LR
    UI[DM-5 module screens] --> API[DM-3 scoped command and receipt boundary]
    API --> C[DM-2 configuration versions and application intent]
    API --> I[DM-4 immutable account registry]
    C --> M[Owning module delegate and original effect ledger]
    M --> C
    M --> K[DM-1 credential metadata and protection checks]
    M --> R[MAM and Risk Authority new-risk admission]
    R --> G[Guardian protection and independent holds]
```

## Proposed interface

| Operation | Input and authority | Response and fail-closed behavior |
|---|---|---|
| Read capabilities and projection | Scoped account/portfolio/firm/system owner and module-specific view grant. Scope comes from server-owned resource mapping. | Allowlisted field projection, field availability, provenance, observed time/freshness and module capability. Authorization precedes paging, counters and filtering. Missing authority yields unavailable, with no foreign target detail. |
| Read version or bounded audit | Authorized configuration handle and exact version, plus history/audit scope where applicable. | Immutable redacted payload when qualified, desired and applied version/digest, application and hold evidence, bounded audit. Missing historical projection remains unavailable. |
| Propose or revise | Explicit per-module proposal scope, typed registered payload, exact ETag/expected desired version and original request identity. | New immutable desired version and receipt after a shared-store commit. Prior applied version is preserved. Schema validation alone is not operational approval. |
| Validate and request approval | Same resource, exact version, separate named scopes, owning module verifier for applicable evidence. | Typed verdict, required evidence and expiry. No runtime effect. Stale, incompatible or unsupported fields remain blocked. |
| Approve or reject | Explicit reviewer grant, recent authentication, proposer separation, exact scope/desired version/schema revision and payload digest. | Durable signed-off verdict from an approved shared authority, with provenance, expiry and revocation. Retry reads the original result. Rejection has no module effect. |
| Apply | Separate apply scope, recent authentication, live approval, current version, module binding, trust and credential checks. | Claim an original operation before effect. The delegate returns evidence for the exact application. Only verified positive evidence can advance applied version. Terminal negative evidence leaves the old applied version. Unknown or partial effects remain held. |
| Inspect/reconcile | Read-only lookup at the owning authority for the original ID, target, version and digest. Receipt owner and original command scope plus recovery scope for reconciliation. | Redacted original evidence. Management can complete the exact shared intent/receipt where evidence permits. No redispatch, retries with a new mutation identity or UI verdict. |

Route names and DTOs are proposals. Preserve existing DM-3 paths, authority
checks and fixture behavior. An explicitly delegated DM-5 view/preview grant
confers no DM-6 mutation privilege. Separate proposing, validating, approving,
applying, recovery and lifecycle capabilities. A caller may use an approved
protective action only through the owning protective authority. Never
route another module's changes through a SHIVA account record.

## Typed configuration persistence

Extend the DM-2 store through an approved, versioned discriminated contract
per module, reusing the authority's existing field types and validators.
Persist module identity, canonical scope, schema revision, immutable
configuration version, payload digest and optimistic version fence.
The store remains the sole configuration version authority. Owning modules
retain their own effect evidence and current operational state.

Add a scoped resource key for configurations that are not account/module
pairs. Only one configuration authority owns a given module/scope resource.
Require atomic snapshot, audit and intent commits and exact compare-and-swap
preconditions. Preserve the legacy two-variant payloads and audit history.
Module variants need additive transactional migrations with an explicit
supported reader version and an old-writer compatibility fence before
new variants are enabled. Unknown payload discriminators or schemas fail
closed. No arbitrary dictionaries, direct file editing or second settings
store. History, rollback, import and export stay gated per module.

Desired state identifies the latest committed proposal. Applied state
identifies the last exact, confirmed effect. A newer desired version does
not grant execution or erase earlier approvals, applied evidence or holds.
A repeat apply of the same intent must use the original receipt. A
hold at the original resource or effect scope blocks competing application,
revision, rollback and relevant lifecycle operations regardless of actor,
session or request key.

| Shared contract | Narrow proposed extension |
|---|---|
| DM-2 configuration store | Registered module schema key, canonical typed scope kind and owner, immutable version/digest, matching approval and application intent. Keep current account/module rows addressable through their original API. |
| DM-3 management API | Explicit module-qualified read, propose, validate, approve, apply and recovery scopes. Deliver typed redacted projection and outcome availability through existing bounded HTTPS admission and receipt paths. |
| Application evidence | Persistent issuer/authority identity and epoch, exact intent binding, durable scoped reservation, lookup-only positive or terminal-negative attestation and trusted verifier with revocation/freshness rules. |
| DM-4 account registry / DM-1 credentials | Reviewed mapping from registry key to module resource identity and named module/purpose binding to exact account reference and version. Reuse retirement and handover checks. |
| MAM / Risk Authority / Guardian / SHIVA | Monotonic account fence generation carried from admission through final new-risk dispatch, explicit protective scope continuity, authoritative obligation clearance for archive and original lookup for lifecycle outcomes. |

Each change needs a narrow approved decision and owning-workstream source pin.
Modules without a qualified shared contract expose only their approved views
and preview capabilities.

## Durable outcome protocol

DM-3's receipt claim, DM-2's application intent and the module's durable
reservation must correlate the original server operation, authority and
generation, target scope, exact version and digest. The dispatcher preserves
the owner-scoped receipt and holds. Delegate reservation and compare-and-swap
must prevent more than one effect across processes. Evidence is issued and
verified by the owning authority and survives its restart. The in-memory
synthetic application issuer is insufficient for this purpose.

1. Commit the management claim and shared intent before delegate dispatch.
   Reserve or deduplicate under the owning module's concurrency fence.
2. Record the authoritative effect/evidence in the owning store. Use a
   single effect/evidence transaction where available. Otherwise preserve
   each durable milestone and the original operation ID.
3. Persist authoritative reconciliation with the original intent and
   applied version in DM-2. Complete the management receipt and release
   its exact hold atomically. Recovery after a crash between these commits
   re-reads original durable evidence and completes only the missing record.
4. Absence establishes non-application only when the delegate can prove
   absence and fence late execution for that exact operation. Stale,
   foreign, incomplete and partial evidence leaves the hold intact.
   Never replay mutation or compensate with a destructive credential or
   lifecycle action.

## Credentials and lifecycle

Use DM-4's version-bound association and DM-1's authoritative metadata
and protected retirement. Extend association only for approved module
and purpose allowlists. Bind immutable account, environment, module,
purpose, canonical reference, credential version and desired configuration
version. Check current authorization, provider availability, revocation
or supersession, and credential/account holds at validation, approval
and immediately before effect. Secret access, if needed, stays in an
authorized consumer path in the owning module. The management layer
receives redacted metadata and no resolved values. No automatic carryover
of historical associations or activation after rotation.

The [lifecycle design](DM6_LIFECYCLE_DESIGN.md) specifies the shared
new-risk fence and protective dependencies. The [authority matrix](DM6_AUTHORITY_REUSE_MATRIX.md)
distinguishes present owners from unavailable management integrations.
The [implementation and qualification plan](DM6_IMPLEMENTATION_QUALIFICATION_PLAN.md)
records decisions required before coding.
