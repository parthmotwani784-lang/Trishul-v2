# DM-6 implementation and qualification plan

## Decisions required before implementation

| Dependency and owner decision | Required artifact | Blocks |
|---|---|---|
| D6-1 Select the first exact module projections and one synthetic delegate. Pin module source revisions and the matching ledger lineage. | Versioned owner approval and explicit availability matrix. Preserve DM-1 through DM-5 pins and review artifacts. | Adding any module route or package integration |
| D6-2 Approve typed payload and scope additions to DM-2 and permission scopes in DM-3. | Versioned discriminated schema, canonical serialization, scope key, allowlisted projection and migration/write compatibility decision. | Persistent proposal, history, review and application |
| D6-3 Approve durable trusted application/approval authority and original effect lookup. | Exact binding tuple, issuer identity and verifier continuity, revocation/freshness policy, durable reservation/evidence protocol and stale/negative rules. | Any apply route and positive/negative reconciliation |
| D6-4 Approve identity and credential binding extension. | Immutable registry-to-module identity mapping, purpose/module projection, credential version and provider evidence, handover and retirement semantics. | Credential-bound configuration effects |
| D6-5 Approve shared new-risk fence and protection contract. | Candidate MAM, Risk Authority, Guardian and SHIVA boundary decision. Prove generation propagation to every admission/dispatch path and continued protective authority. | Pause, resume, disable, archive |
| D6-6 Approve any operational assets/profile/host and later launcher supervision. | Separate deployment trust, browser isolation and readiness/quiescence decision. | Operating the UI beyond disposable fixtures |

The current task approves none of these code or deployment changes.
No product changes, services, brokers or datastores are activated.

## Ordered implementation after approval

1. Pin the approved source and build a capability catalog and redacted,
   read-only projections. Reuse existing typed module validation and DM-3
   explicit scopes. Verify ownership before scope selection or diagnostic
   enumeration. Report unavailable/unknown consistently.
2. Add the one approved typed configuration variant, audited immutable
   history and exact digest/ETag validation. Test the transactional
   migration forward and rollback-on-error using disposable copies. Keep
   old rows and old-client behavior. Enable the variant only when supported
   readers, writers and authority configuration are in place.
3. Add the exact original-operation delegate contract and durable verification
   to the approved synthetic writer. Require current independent approval.
   Exercise desired/applied separation before any additional module.
   Provide read-only original effect lookup and managed receipt completion.
4. Add the approved credential and lifecycle operations in dependency
   order. First prove safe read/status, then new-risk fencing with
   protection, resume after fresh authority, durable disable and archive
   with complete reconciliation. For any unproven path keep the command
   unavailable. Repeat proofs for every new delegate instead of allowing
   capability inheritance.

## Acceptance and fault matrix

| Area | Required positive and negative evidence |
|---|---|
| Source and package regression | CPython 3.14.11. Preserve at least the frozen 638 source and 640 wheel cases, plus new tests. Run strict mypy, Ruff, formatting, locked dependency checks, wheel rebuild hashes and isolated import provenance. Browser exercises authorized flows through verified disposable HTTPS. |
| Schema and migrations | Unknown discriminator, malformed payload/units, typed decimal invariants, unknown fields, stable canonical digest, rollback-on-failure and unsupported old writer. Check historical versions are immutable and prior approvals survive revision. |
| Auth and scope | Grant withdrawal and session replacement, CSRF/TLS, cross-account/module/purpose, wrong scope kind, unauthorized page/cursor, proposer versus reviewer, stale ETag/revision, foreign or stale approval, wrong credential version/revocation and held lane. |
| Application | Original version and digest attestation, matching positive and negative outcomes, zero inferred success when provider is unavailable, no advance on partial effect, competing actors and keys, scope-level serialization. |
| Durable recovery | Actual subprocess exit before reservation, after reservation, during provider effect, after durable evidence, after shared applied-version commit and before management receipt commit. Reopen with different worker and verify original lookup only. Reject forged or stale same-shape evidence, preserve an unrelated hold and refuse repeated effects. |
| Lifecycle | Compete reserve/prepare/dispatch against pause; include admitted in-flight unknowns. Verify a committed fence survives restart, safe protective actions still have the required lease and credentials, resume clears only its exact fence, disable stays durable, and archive refuses open or unresolved obligations. Exercise all selected writer paths, not just an admission-only runner. |
| Operations and resource budgets | Qualify quiescence, bounded status reads, rollback limits, durable storage/restore on disposable fixtures and no cross-workstream impact. Production physical durability, provider, broker and independently hosted integration require later approval. |

Publish raw evidence and checksums, identify actual tested source and
dependency provenance, and hold independent implementation review before
expanding the scope. No automatic DM-7 promotion.
