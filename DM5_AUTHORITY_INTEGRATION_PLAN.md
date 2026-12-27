# DM-5 authority, availability and implementation plan

## Integration and decisions

The management shell presents projections and typed proposals. Server
authorization stays in the established session, account/module/purpose and
scope checks. Module scope is selected server-side from the authorized
inventory. DM4-R02 registry scopes confer no permissions for any new module
operation. Review, application and recovery stay separate.

| Surface | Owning reusable service | Available now or gate |
|---|---|---|
| Account navigation and versions | DM-4 registry, DM-2 shared configuration and DM-3 management receipts | Existing scoped directory, account current desired/applied state, separately authorized bounded audit and receipt lookup. Do not route another module's settings through the SHIVA account record. |
| Profile, risk and Guardian | Existing account eligibility, ledger/policy ledger, Guardian scheduler and stores | DM-5 proposes redacted, bounded projections. Reuse existing policy owners for validation and later commands. Pause, resume, disable, archive and risk/protection decisions remain with DM-6. |
| SHIVA | Existing execution service and DM-1 credential service | Credential metadata and authorized fixture operations stay in their existing flow. Module settings, execution delegate and any order action are unavailable. |
| RulesWatcher | `WatchStore`, its health projection and existing reviewed register path | Source and health projection requires approval. The register/publish path must retain reviewed source and independent authority. No transport dispatch, fetching or scheduling in a screen. |
| Data Factory | `DatasetStore` and canonical manifest read path | Offline coverage fixture may be presented after approval. No data ingestion, mount, catalog activation or reshaping. |
| Night Backtester | Existing orchestrator and persistence/compute ports | Show approved read-only job and dataset projections. No job creation, restart, checkpoint change or heavy run. |
| Notifications | Existing routing, monitoring and provider ports | Show typed masked settings and read-only health once approved. Runtime policy update, recipient admission, test send and delivery are gated. |

Do not copy module validators, risk decisions, policies, credential storage
or persistence into management UI. `ConfigPayload` currently supports two
variants. A new module variant or separate authority-managed projection
requires a narrow approved contract decision first. Specify the owner,
schema/version, migration, immutable history, scope, conflict detection,
exact desired-version evidence, delegate and offline acceptance probe for
each variant. Under no circumstances use arbitrary dictionaries or file
inputs as a substitute for a typed contract. No new endpoints are delivered
with this design.

## Versions, audit, import and export

In the first offline implementation, show current version evidence and
only the bounded audit an authorized server can return. Present historical
payloads, diff and rollback as unavailable where the projection is absent.
Future diff compares redacted, exact versioned payloads with field units
and flags removed, sensitive and unavailable values distinctly. Future
rollback is a fresh proposal against current approvals, credential validity
and module authority. Never replace an applied version via a local restore.

Propose allowlisted non-secret export with module, contract revision, field
units and redacted provenance. Exclude credential references, opaque
authorization handles, targets, partner addresses, private paths and
runtime operational state. Import, if separately approved, accepts only
matching allowlisted schema and module, applies size limits and strict
validation, previews the immutable difference, and requires explicit
proposal. Import cannot execute, approve, overwrite a version or mint
authority. Both actions remain gated until approved routes and redaction
tests exist.

## Proposed implementation sequence after approval

1. Approve module visibility, field classifications and projection owners.
   Identify the first offline module projections and choose whether any
   separately scoped proposal endpoints are part of the initial slice.
2. Implement navigation and typed read-only cards using disposable fixtures
   or explicitly approved existing read ports. Show gated controls as
   unavailable. Confirm the frozen dashboard, DM-4 and launcher boundaries.
3. Add typed proposal previews only for approved contracts. Exercise scoped
   authorization, stale and concurrent changes, expiry and grant withdrawal.
4. Qualify browser accessibility, secret exclusion, cross-account/module
   isolation, fixture display, desired/applied distinction and original
   receipt recovery. Run the frozen test suite and actual wheel qualification
   when code is authorized.

Owner decisions are the order of module projections, which proposal fields
to authorize, and whether to approve new typed variants or a module-owned
adapter. DM-6 still owns runtime delegate and lifecycle approval. DM-7
remains the launcher integration gate. Stop at DM-5 design approval.
