# VISHNU Strategy Artifact Qualification Report (V5)

> Historical evidence; see [independent corrections and qualification](VISHNU_INDEPENDENT_REVIEW_REPORT.md).
> Snapshot/hash integrity, approval state, account/rule scope, time and public injection
> checks were corrected on 2026-12-27. Production authentication/persistence remain gated.

**Stage:** V5 — Strategy artifact and approval lifecycle
**Workstream:** VISHNU (TRISHUL V2 strategy research & qualification)
**Verified baseline:** eb60f493d304a03419e8dfd3364adc8162a50f59
**Tests:** test_artifact: 15 passed

## 1. Purpose

V5 implements immutable versioned strategy artifacts and the approval lifecycle: research completion, strategy validation, robustness qualification, account compatibility, trusted approval, runtime activation, and trade admission are separate stages. A qualified or approved strategy never receives execution authority; approval never authorizes broker dispatch.

Reuses A08 immutable-artifact-approval principles (content-addressed revisions, approval vs activation separate, digest integrity at risk boundaries).

## 2. Components

### `src/vishnu/artifact.py`

- `artifact_hash_of(artifact)` — content-addressed SHA-256 hash over the canonical artifact JSON (strategy/experiment identity, frozen engine provenance, parameters, feature and dataset fingerprints, validation and robustness evidence, cost assumptions, rule/account compatibility evidence, status). Any field change → new artifact ID; tampering detected by hash mismatch.
- `ArtifactStore` — append-only store keyed by `artifact_id`:
  - Round-trip store/retrieve preserves content exactly.
  - Duplicate artifact identity with different content is rejected (`duplicate artifact identity with different content`).
  - `verify(artifact)` detects tampering and mismatched evidence before any read is trusted.
- `ApprovalLifecycle`:
  - `approve(artifact_id, evidence_digest, reviewer, proposer, accounts)` — approves only when: reviewer is a trusted synthetic identity, reviewer ≠ proposer, evidence digest is 64 hex chars, scope accounts are unique integers in 1–100, artifact exists and is untampered; stale approvals (artifact/content changed after approval) are refused.
  - `revoke(artifact_id, revoker)` — revocation only by trusted identity distinct from... revocation recorded; rejected strategies and evidence preserved (never deleted).
  - `is_approval_valid(artifact_id)` — validity checks identity, digest, scope, staleness, revocation.
  - `authorizes_broker_dispatch(artifact_id)` — always `False`; approval never authorizes broker dispatch; activation remains a separate gated decision.
- Rejected strategies and their evidence are preserved for research memory.

## 3. Evidence

- 15 artifact tests pass: content-addressed hash determinism, tamper detection, store round-trip, duplicate identity rejection, tampered artifact rejection, approve/revoke, untrusted reviewer/revoker rejection, proposer == reviewer rejection, bad evidence digest/scope rejection, unknown artifact handling, tampered-approval refusal, broker dispatch never authorized.
- `store.verify()` gate confirmed before reads; tampered store entries fail verification.
- Approval/activation separation tested explicitly: an approved artifact still reports `authorizes_broker_dispatch() == False`.

## 4. Limitations

- Trusted reviewer set contents are synthetic placeholders; owner defines the real trusted reviewer set (see `VISHNU_REMAINING_INTEGRATION_GATES.md`).
- A24 registry handover and runtime activation remain gated (V6 interfaces only; no cross-branch integration).
