# DM-3 management API design v1

Status: **PROPOSED — design approval required before product implementation**.
Date: 2026-12-26. Owner authorizes detailed DM-3 design only. Approach B is
retained. No DM-1/DM-2 reopening, phase promotion, deployment or publication.

## 1. Verified context and evidence

Repository: `https://github.com/parthmotwani784-lang/Trishul-v2`.
Worktree: `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-dashboard-management`.
Branch: `feature/dashboard-configuration-management`.
Verified clean starting HEAD: `5f6f411c6fc47bc952d2520f9f0be9c538658afd`.
Baseline ancestor: `eb60f493d304a03419e8dfd3364adc8162a50f59`.
Runtime pin: CPython 3.14.11. The frozen runtime source is unchanged since
`98fd55a88b75e826de289ed6ef97160241da1e91`.

Owner-reported independent review: 442 manifest entries, 130 Python wheel/source
matches, 264 preserved files, 409 installed DM tests, both installed-wheel probes
and reproducible wheel hashes. Local existing evidence is in
`docs/qualification/dm-wheel-packaging/accepted-run/`; the candidate wheel hash is
`46b9ee09643359c6c0ebbd10c36aaee0b047345952e6f00d11efad04d6b73179`.
Historical editable-install failures remain evidence; subsequent successful wheel
qualification supersedes that packaging gap. No DM-3 runtime tests have run.

Read together with the other four DM3 documents, `AGENTS.md`,
`docs/{MASTER_BLUEPRINT,ROADMAP,PROJECT_STATUS,ARCHITECTURE_DECISIONS,MIGRATION_POLICY}.md`,
the five existing DASHBOARD_MANAGEMENT design documents, DM1_DM2 closure,
qualification and invariant reports, and `HANDOFF.md`. Earlier design prose about
overrides, unknown-state reapply and old-version rollback is historical; current
owner restrictions and frozen lifecycle verification prevail. No admin bypass is
proposed. No governing document or frozen report is rewritten by this design.

## 2. Scope and non-goals

DM-3 will add an independent HTTPS request, session and authorization boundary
around existing shared services after approval. It will not add financial policy,
an alternative configuration lifecycle, a second configuration store or a secret
store. No browser request may supply trusted evidence or set a lifecycle state.
An API operation's acceptance is distinct from external application confirmation.

Only synthetic providers, scoped fixture principals and disposable databases are
eligible for a later DM-3 implementation qualification. Production trust-provider
and module integration are unavailable by default. The management listener is
not implemented or started by this task. DM-4 through DM-8 remain unauthorized.

The design includes reserved typed interfaces for later capabilities. Their
appearance in a matrix is not implementation authorization. Missing authoritative
integration returns `503 capability_unavailable` after authorization, never a
synthetic success on an operational account. Capability discovery is read-only.

## 3. Service and trust boundaries

```mermaid
flowchart LR
    B[Untrusted browser at management HTTPS origin] --> T[Bounded TLS / HTTP admission]
    T --> S[Independent session and scope checks]
    S --> C[Typed commands / conditional writes]
    C --> J[Request receipt and dispatch journal]
    J --> F[Frozen configuration store and lifecycle]
    J --> K[Shared credential service]
    A[Trusted authority ports / offline fixtures] --> F
    A --> K
    M[Existing monitoring HTTP service] --> R[Existing read-only projections]
```

| Boundary | Rule |
|---|---|
| Browser → listener | Exact loopback endpoint and HTTPS origin; bounded parser, authenticated session, CSRF and scope before dispatch |
| Monitoring → management | No credential reuse, imported Principal, proxy, CORS grant, iframe bridge or mutation routing |
| HTTP → shared services | Explicit command mapping only; no generic transition/deserializer for evidence; server computes authority and scope |
| Request journal → DM stores | Records transport intent/receipts only; cannot establish applied, rejected, not-applied or safe handover |
| Authority port → service | Genuine exact-operation/version evidence verified again by frozen foundation; user role alone is insufficient |
| Same OS user | Not a hostile-process security boundary; separate process/auth/TLS reduces accidental authority sharing, not OS compromise |

Management owns a separate process and explicit lifecycle. Existing monitoring
`src/trishul/dashboard/web.py` remains unchanged, including POST/PUT/PATCH/DELETE
405 rejection. PR #30 at `add6756` remains an unmerged reference only.

## 4. Reuse inventory and actual interface limits

| Owning source | Reuse | Constraint observed in frozen source |
|---|---|---|
| `src/trishul/credentials/interface.py` | `CredentialService`, redacted result types | Internal `resolve_secret` has no HTTP route. Protocol revocation signature is narrower than synthetic evidence-bearing implementation; adapter must require evidence capability explicitly. No blind duck-typing fallback |
| `src/trishul/credentials/synthetic.py` | Write, metadata, verify, replace/rotate, confirm, revoke, interrupted rotation | Offline only. Authorization verifier requires genuinely issued exact capability/context; protective evidence must come from configured authority, not request fields |
| `src/trishul/credentials/persistence.py` | Durable metadata/operation queries and claim state | Trusted internal port, not browser-write API. No secret persistence here |
| `src/trishul/contracts/credential.py` | Canonical CredentialRef/Purpose, evidence types | Ref is ownership metadata, never authorization. No browser deserialization into authorization/evidence contracts |
| `src/trishul/configuration/store.py` | Create/read/list, named apply/reconcile/rollback helpers, constrained internal transitions | Public graph transition is not an endpoint. Only current read and full record lists are public; old snapshots, bounded paging and same-version CAS are not public read/write APIs |
| `src/trishul/configuration/lifecycle.py` | Single policy shared by reducer and store | Reducer results are not durable effects. Pure rollback reducer only prepares approved; store `rollback_completed` also applies |
| `src/trishul/contracts/config_management.py` | `AccountConfigPayload`, `CredentialConfigPayload`, immutable intent/record/evidence | Only two payload kinds exist. No catch-all module settings dictionary; account numbers/login/broker/server are sensitive identity fields |
| `src/trishul/contracts/types.py` | Frozen/extra-forbid contracts and UTC/identity types | New HTTP DTOs must be distinct allowlists, not automatic export of every field |
| `src/trishul/dashboard/{web,service}.py` | Read-only behavior/regression references | Do not reuse Basic auth store or monitoring Principal as management authorization |
| `scripts/{qualify_dm_wheel,package_dm_closure}.py` and existing raw evidence | Installed-wheel qualification pattern and frozen manifests | Do not overwrite old artifacts or represent source-mode imports as wheel evidence |

No reproduced frozen-foundation defect was found or is claimed by design review.
Public-interface gaps below are integration gates, not permission to patch DM-2.

### Public-interface gaps and chosen fail-closed handling

1. **Versioned/history reads:** current `get` includes audit but history snapshots
   are private. DM-3 must not access `_conn` or `_payload_for_version`. Reserve
   the history payload endpoint as unavailable until a separately reviewed shared
   bounded read projection exists. Redacted audit/current-version reads can use
   the public record under configured cardinality bounds.
2. **Concurrency:** `desired_version` alone cannot detect two lifecycle changes
   within one version. DM-3 uses an exclusive single-writer facade, per-object
   lock, exact ETag re-read and named operation call under that lock. Standalone
   DM writers must be disabled in this mode. If that exclusivity cannot be
   enforced, mutation readiness is false. Do not emulate missing cross-process
   CAS using HTTP checks. Later shared-writer changes require separate review.
3. **Rollback preparation:** store `rollback_completed` applies as well as creates
   a version. There is no public store preparation-only operation. Expose a
   nonmutating plan plus an authorized request marker, not this helper masquerading
   as preparation. Actual new-version rollback execution is reserved/unavailable
   until a safe shared preparation interface is approved. Never create an
   alternative rollback version store.
4. **Trusted authorities:** frozen defaults are synthetic. Wire configured ports
   to those exact trusted instances only in an offline fixture. HTTP roles cannot
   mint a confirmation, handover, scope fence or approved financial policy.
   No module delegate implementation in DM-3. Operational mode stays unavailable.
5. **Bounded collection:** existing list methods materialize all matching records.
   DM-3 initially enforces preprovisioned caps (200 scoped configurations/account,
   500 audit entries/record) and disables list/history when exceeded; no global
   `list_by_module/state` for account-scoped requests. Scalable shared paging is a
   future read-interface gate. Do not query unscoped data then filter it.

## 5. Management-owned state without parallel domain storage

Proposed `management_security.sqlite` is an auxiliary authentication/transport
store with its own path, not a configuration database. It may contain principal
scope assignments, high-entropy authentication verifiers, opaque resource-handle
ownership mappings, request intents, redacted receipts and security audit rows.
It must not contain configuration payload snapshots, secrets, trusted outcome
evidence, financial state or a copied lifecycle graph. DM-2 remains the single
configuration database; DM-1 retains credential metadata and provider authority.
Session bearer values and CSRF values are memory-only; restart invalidates them.

The auxiliary schema and migrations are proposed in
[recovery design](DM3_RECOVERY_AND_THREAT_MODEL.md); no database is created today.
Owner approval of this design approves only the stated auxiliary purpose, not
parallel configuration persistence. Runtime paths are fixed startup configuration,
never request input. Trusted handle index corruption disables affected access;
it does not transfer ownership or fall back to globally scanning objects.

## 6. Typed command and response conventions

All contracts below are proposed, version 1, strict UTF-8 JSON, extra fields
forbidden. Endpoint-specific schemas have no general `settings`, `state`,
`approved`, `applied`, `allow_from_unknown`, `authority`, `fencing_token`,
`handover_evidence`, `confirmation`, `unresolved_protection` or raw SQL fields.
Payloads use the two frozen discriminated types and a stricter HTTP field mask.
Only DTO fields explicitly listed in the endpoint matrix are accepted.

Every mutating domain request requires an opaque `Idempotency-Key` (UUID4) and,
for an existing resource, exact strong `If-Match`. Server allocates receipt ID,
domain operation identity, config ID and any new credential reference. Client
keys are not passed straight through as domain IDs. Principal/account scope is
derived from the session and server-owned mapping, never from a body override.

| Contract | Fields / meaning |
|---|---|
| `CommandContext` (internal only) | Authenticated principal, current grant epoch, exact resource/account, server operation ID, named capability, trusted timestamp; never bound from JSON |
| `MutationPrecondition` (headers) | Idempotency UUID; If-Match opaque revision token for existing object |
| `OperationView` | `schema_version`, `receipt_id`, `kind`, `account_handle`, `resource_handle`, `transport_status`, `domain_state`, `desired_version?`, `applied_version?`, `reconciliation_required`, allowlisted `error_code?`, `updated_at` |
| `ConfigView` | Handle, account handle, module, desired/applied versions, domain state, payload kind, authorized redacted fields, `etag`, capabilities; no serialized approval evidence or application issuer internals |
| `CredentialView` | Opaque handle/ref when authorized, purpose, provider label, version, revoked/staged/unknown indicators; no notes, provider target or secret |
| `AuditView` | Server event ID, enumerated action/result, scoped actor alias, timestamp, version references; no caller reason text, raw identity or secret |
| `ErrorView` | `schema_version`, fixed `code`, safe literal `message`, opaque `request_id`, optional authorized `receipt_id`; never exception or validation input |
| `Page[T]` | At most 50 authorized items, opaque scoped expiring cursor; no unscoped totals or global counters |

`transport_status` values: `accepted`, `dispatching`, `recorded`, `unknown`,
`rejected_before_dispatch`. `recorded` means a verified shared result was recorded,
not necessarily applied. `domain_state` preserves the exact underlying lifecycle
label or null if no trustworthy state is available. HTTP 202 never means applied.

`ConfigDraftCreate` accepts a known account handle, supported module and
`AccountDraftInput | CredentialReferenceInput`. Server fixes new account
`execution_enabled=false`, rejects live activation, and never silently drops a
requested true flag. New immutable account identity allocation/onboarding is
reserved for DM-4; DM-3 uses authorized preprovisioned fixture identities.
Credential reference inputs are checked against same-account DM-1 metadata;
unknown/revoked/mismatched references are rejected before persistence.

`SecretEntryInput` uses a write-only `SecretStr` field, max 16 KiB encoded secret
inside a 32 KiB request. It is transient until the DM-1 service call. Operation
logs store a keyed comparison tag, never plaintext or unsalted secret hash.
Auth credentials, TLS private keys, session tokens and CSRF values are also
secrets and never enter generic response serializers. Authentication cookie and
CSRF bootstrap token are explicit protocol exceptions transported only over TLS.

## 7. Future capability preservation

| Later capability | Typed extension boundary, not DM-3 implementation |
|---|---|
| Account wizard / number, login, broker/server | Immutable identity input at creation; scoped field permissions, later re-onboarding for identity changes; alias-only edits cannot transfer authority |
| Trading/investor passwords; API keys/tokens/certificates | Same DM-1 write-only secret command and purpose enum; no secret resolution route; arbitrary uploaded executable/file paths forbidden |
| Prop rules and evaluation | Versioned verified rule binding; Firm Intelligence decides validity; no automatic risk relaxation |
| BRAHMA, VISHNU, SHIVA, MAM, Risk Authority, Guardian, RulesWatcher | Register module-specific DTO, safe validator and authoritative delegate only in DM-6 or separately approved task |
| Data Factory, Night Backtester, Prop Firm Simulator, Notifications | Module-owned typed configuration and bounded diagnostics adapters; no backend/service imports solely to make a screen work |
| Launcher start/stop/diagnostics/readiness | Separate named scope and control adapter, preserving StartupLock and protective shutdown; not a shell-command endpoint |
| Unified future dashboard | Management-sensitive page must run under its own trusted HTTPS origin. HTTP monitoring page can navigate there; no secret-bearing cross-origin fetch or embedded management iframe |

Initial capabilities list returns explicit `unavailable` plus a fixed gate code for
all missing module types; no permissive generic JSON PATCH or arbitrary RPC route.

## 8. Decisions proposed for owner approval

Approve a single exact IPv4 loopback HTTPS origin, externally provisioned private
CA/leaf with explicit manual browser-profile trust, synchronizer CSRF header,
opaque server-side sessions, high-entropy independent management login secret,
deny-by-default account/module scopes, bounded offline service, auxiliary
transport journal and the limited initial endpoint set. Details and acceptance
checks are in the companion security, matrix, recovery and plan documents.
No default owner role with financial authority is proposed. No implementation
approval is inferred from document creation. Stop at the design gate.


## Implementation authorization corrections

DM3-C01 authorizes the original receipt only after current authority is checked,
with the original If-Match included in command identity. DM3-C02 holds
collections that lack module- and purpose-bounded public reads. DM3-C03 limits
mutations to stores freshly created and exclusively owned by the offline
composition root. DM3-C04 ties occupied lanes to domain identity across
principals and retains a timed-out command's slot. DM3-C05 limits the stdlib
transport to offline fixture qualification. Review the remaining acceptance
work in DM3_REMAINING_INTEGRATION_GATES.md.
