# DM-1/DM-2 public mutation and invariant matrix

Scope: native offline closure of DM-T01 through DM-T08 from checkpoint
`3d0f771eb3cea15d329eecfdd846de9d0b8cb8f2`. This is a review candidate,
not phase acceptance. DM-3 through DM-8 and production authorities remain gated.

The authoritative reducer is `ConfigurationLifecycle._transition`. All store
transitions and public lifecycle helpers use it. The legal-transition graph
identifies candidate edges; evidence, scope, unresolved-effect and exact-version
checks must also pass. A graph edge alone grants no authority.

| Operation | Public entry points | Mandatory invariants and durable result | Behavioral coverage |
|---|---|---|---|
| Draft creation | store/lifecycle `create_draft` | Typed payload revalidated; investor execution denied; credential payload account matches record; desired=1/applied=0. Store atomically inserts record, immutable snapshot, audit and operation. | Existing store/lifecycle, DM-R/S, boundary matrix |
| Validation | store `transition`; lifecycle `validate`, `validation_failed` | Legal predecessor; immutable identity and same-version payload; unresolved application cannot be hidden by validation or failure. Superseded new version must pass validation before approval. | Every-state attacks; superseding-version positive control |
| Approval request | store `transition`; lifecycle `request_approval` | Legal predecessor; request is not approval. Approval requirement cannot be downgraded through store arguments. | Existing approval cases; policy-downgrade test |
| Approval | store `transition`; lifecycle `approve` | When required, genuine trusted-instance evidence binds config, account, module, exact new version, canonical payload digest, operation and validity window. Evidence is stored with the state. Optional evidence, when presented through generic transition, is also verified. | DM-R/S; direct foreign approval; revoked approval at application |
| Rejection of proposed change | store `transition`; lifecycle `reject` | Cannot reclassify an unresolved external application as a proposal rejection. | Every-state and direct-helper attacks |
| Application intent | store `record_application_intent`, generic `transition(...applying)`; lifecycle `apply_started` | Eligible approved/rejected-with-proof/restart state; current required approval reverified; exact authorized delegate. New immutable `ApplicationIntent` separates external operation from later audit IDs. Store commits intent, state, revision, audit and operation together before delegate invocation. | T02/T03/T05; atomic intent failure; competing writers |
| External application | store `apply_configuration` | Exact requested version and delegate checked before intent. No unresolved retry; intent is committed first. Exceptions leave `applying` occupied. Completed same-operation replay returns the persisted result without invoking the delegate again. | Positive application; exception, real process exit, concurrent and idempotent tests |
| Applied confirmation | store `application_confirmed`, generic `transition`; lifecycle `application_confirmed` | Genuine positive evidence from the original delegate instance binds original operation/config/version/digest. Latest audit ID cannot replace application identity. Only exact confirmed existing version becomes applied. | T01/T05; all completion entry points; identity/freshness/revocation cases |
| Definitive rejection | store/lifecycle `application_failed`; generic `transition` | Genuine `rejected` evidence verified against original intent and actual issuer; caller-created or unrelated rejection cannot clear occupancy. | T03/T04; rejection across all completion entries |
| Proven non-application | same failure paths and `reconcile_application` | Genuine `not_applied` evidence is distinct from rejection and unknown; scope/identity/authenticity checks are identical. | Outcome matrix; safe retry positive controls |
| Unknown outcome | store/lifecycle `application_outcome_unknown`; generic `transition` | Preserves original intent; changes only lifecycle event identity; reconciliation stays required. No boolean override. Missing confirmation cannot establish applied or failed. | T01/T02/T05; unknown-state attacks |
| Reconciliation | store `reconcile_application`, completion helpers and verified generic completion | From applying/unknown, verify original exact intent, issuer, evidence freshness and substantive outcome. Applied, rejected and not-applied are classified separately. No speculative external call. | 18 state/entry/outcome combinations; restart controls |
| Retry/restart | `apply_configuration`, `record_application_intent`, generic transition, `apply_started`/`restart_required` | Unknown intent blocks all escape paths including conflict, rejection, restart and rollback. Retry requires previously verified rejected/not-applied result. New external operation ID is unique. No duplicate reapplication of an already applied version. | T02/T03; helper matrix; exception/crash/restart; safe retry |
| Supersede | store `transition`; lifecycle `supersede` | Next version only; immutable account/broker/server/login/platform/environment identity; typed payload; immutable old snapshot; old approval cannot approve new version. | Version/snapshot regressions; identity and investor tests |
| Rollback request | store/lifecycle `rollback_pending` | Only legal settled predecessors; no unresolved effect shortcuts. No applied-version mutation. | T06; state matrix |
| Rollback preparation | lifecycle `rollback_completed`; store verified preparation | New contiguous version of current typed payload, exact trusted approval; no historical payload substitution. Pure reducer returns approved and invokes no external effect. Credential applicability and current execution permissions are unqualified: credential payloads and execution-enabled account payloads fail closed. | Pure-reducer side-effect guard; obsolete/uncertain credential/permission refusal |
| Rollback completion | store `rollback_completed` followed by shared application path | Commit new version and intent, invoke delegate, verify exact new-version result. `rolled_back` and applied-version advancement require an existing prepared rollback intent plus positive receipt. Unknown leaves old applied version unchanged. | T06; rollback-positive and unknown-reconciliation cases |
| Conflict marking | store generic transition; lifecycle `conflict` | Cannot clear an unresolved application or change security-sensitive fields. | Every-state/direct-helper cases |
| Configuration migration | store constructor, `migrate` | v3 adds context, revision and append-only application identity table; DDL and version publication transactional. Legacy applying/unknown/failed lacking original intent remains blocked; no reconstruction from latest event ID. | v1/v2 existing migration cases; v3 failure rollback; legacy refusal |
| Credential creation | service `write_credential` | Genuine scoped authorization, fresh fence; new opaque reference; write intent before synthetic provider; redacted durable metadata. | Credential ref/redaction/provider regressions |
| Replacement | service `replace_credential` | Verify replacement capability, then use the same new-reference staging operation as rotation; never overwrite old secret or old version. | T07; all condition combinations for replacement; failed staging; concurrent writers |
| Rotation staging | service `rotate_credential` | Verify rotation capability, exact reference/metadata version and ownership; transactionally claim both old and new references before provider mutation. Old usable credential retained. | Existing rotation tests; all condition combinations; failures/concurrency |
| Rotation confirmation / retirement | service `confirm_rotation` | Fresh genuine unrevoked handover for exact account/operation/refs/consumer; **all five conditions must be True**; exact successor versions; both provider entries and live unrevoked metadata checked. Durable staged→confirming CAS fences retirement across services. | T08; all 32 verdict combinations for each staging entry; stale/future/revoked/foreign evidence |
| Credential revocation | service `revoke_credential` | Genuine positive exact scoped protection evidence and matching consumer; existing rotation claim blocks deletion of either credential. Independent authorization fence is still required. | Existing DM-R/S tests; consumer-scope and pending-old/new refusal |
| Credential recovery | service `reconcile_interrupted_rotation`; constructor reconstruction | Rebuild durable refs/phases only, never secrets; preserve uncertain claims. `confirming` cannot blindly retry retirement. Cross-account terminal recovery denied. | Existing restart cases; replacement restart; interrupted retirement |
| Credential observations | `read_metadata`, `resolve_secret`, `verify_credential` | Ownership, revocation and scoped resolution authorization; investor execution denied; result/audit redaction. Verify is not trade authorization. | Redaction, ref, provider and prior authority regressions |
| Alias changes / multi-module account configs | draft creation, new-version transitions | Existing normalized global alias uniqueness checked inside writer transaction; immutable account key and native identity; alias cannot transfer ownership or evidence. Credential payload scope matches record. | Existing DM-S08 and isolation regressions; identity matrix |

## Boundary and persistence ports

`ConfigurationStore.get`, `get_by_operation`, `get_operation`, `list_by_account`,
`list_by_module`, `list_by_state`, `lifecycle` and `close` grant no external
application authority. `lifecycle` exposes the same reducer and trusted fixtures;
its returned immutable records are not persisted effects.

`CredentialMetadataStore` (`get`, `put`, `delete`, `all_for_account`,
`record_operation`, `get_operation`, `update_operation`, `list_operations`,
`claim_confirmation`, `migrate`, `close`) and raw provider
`write/read/delete` are trusted implementation ports, not authenticated end-user
operations. They must not be exposed as management endpoints. The service is the
credential authorization boundary. DM-3 authentication/HTTP remains unimplemented.
Protection and approval fixture issuance methods are trusted test controls, never
operator inputs or production attestations.

## State coverage

The behavioral matrix reaches all 15 states through supported fixture paths:
draft, validated, awaiting_approval, approved, applying, applied,
validation_failed, rejected, conflict, restart_required, application_failed,
application_outcome_unknown, superseded, rollback_pending and rolled_back.
For each, unverified failure, rollback completion, future applied version,
future desired version and approval-policy changes are rejected without durable
mutation. Positive tests separately exercise legal evidence-bearing outcomes.

## Limits requiring independent review

Authorities and providers remain synthetic and same-process. Losing a fixture
issuer's registry does not create replacement authority: original intent remains
blocked. Real process-exit tests prove durable intent occupancy, not physical
power-loss durability or production attestation recovery. General historical
rollback, credential applicability and permission-authority integration remain
unqualified. No native credential store, active database, broker, monitoring
service or frozen financial workstream was modified.
