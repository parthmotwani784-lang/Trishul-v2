# DM-1/DM-2 authority closure candidate

Owner request: reproduce DM-T01–DM-T08 at `3d0f771`, consolidate the public
authorization/lifecycle boundary, retain previous evidence and stop for independent
DM-1/DM-2 review. Baseline is `eb60f493d304a03419e8dfd3364adc8162a50f59`.
Only the dashboard-management worktree and branch were changed. No phase promotion
or production readiness is claimed.

## Failing before

The original 187 local behavioral tests passed on CPython 3.14.11. Eight additional
behavioral tests then reproduced all eight reported unsafe behaviors against the
unchanged checkpoint source. Raw command lines, interpreter, collection, assertions
and exit codes are preserved in
`docs/qualification/dm-authority-closure/baseline-dm.txt` and `failing-before.txt`.
The same eight tests are part of final qualification; assertions were retained.

## Consolidated correction

| Finding | Correction |
|---|---|
| T01 | Every completion path verifies original immutable application operation, config, version, canonical payload digest and original trusted delegate instance. |
| T02 | Deprecated `allow_from_unknown=True` is rejected. No public boolean grants reconciliation authority. |
| T03 | The central policy requires verified rejection/non-application for failure from every mutation entry, so generic failure cannot enable retry. |
| T04 | Rejection and not-applied receipts undergo issuer authenticity, immutable-copy, scope, identity, freshness, revocation and substantive-outcome checks. |
| T05 | Durable `ApplicationIntent` is independent of lifecycle/audit `operation_id`; v3 stores original identities separately and transactionally. Unknown events cannot overwrite them. |
| T06 | Generic applied/rolled-back changes require positive exact-version confirmation and the proper original intent. Rollback creates an authorized new version, commits intent and follows the normal application path. Unqualified credential/permission rollback fails closed. |
| T07 | Replace and rotate share new-reference staging. The original provider target and metadata are retained until verified handover. Durable claims fence competing mutations on old and new refs. |
| T08 | Genuine handover authenticity is separate from its verdict: all five mandatory conditions must be True, with exact successor refs, authorized consumer, freshness, unrevoked evidence and live usable metadata/provider entries. |

The single configuration policy is `ConfigurationLifecycle._transition`, used by
the store's generic transition and all public lifecycle helpers. Reducers do not
invoke external applications. Store orchestration commits intent before invoking
the synthetic delegate. A transaction contains record, immutable payload version,
safety context, application identity, revision, audit and operation log. Revision
comparison fences competing writers even when audit operations reuse an ID.

Application outcomes remain distinct: applied; definitive rejection; authoritative
non-application; unknown. Unknown effects cannot escape through conflict, restart,
rollback, validation, proposal rejection or a new intent. Required approval is
reverified before application. Completed same-operation replay causes no new
delegate invocation. Exceptions preserve the original applying intent.

Credential staging claims are transactional across separate metadata-store
connections. Rotation confirmation atomically claims the retirement phase before
deletion; interrupted retirement cannot be blindly retried. Provider/metadata
staging failure retains the original usable credential and the unresolved claim.
There is no administrator bypass or real native-store mutation.

## Provenance corrections

Actual starting HEAD was `3d0f771eb3cea15d329eecfdd846de9d0b8cb8f2` on
`feature/dashboard-configuration-management`; visible working tree was clean.
Baseline and checkpoint ancestry were verified locally. The branch-specific
inventory uses `baseline..HEAD`, never `--all`; all 23 pre-existing post-baseline
commits were preserved. Their subjects include references to other workstreams in
documents, but the actual source diff contains only DM configuration/credentials
and their two contracts. No unrelated source contamination was found.

Two credential regression files (`test_dm_r_corrections.py` and
`test_dm_s_corrections.py`) existed locally but were ignored and absent from Git's
checkpoint tree. Their canonical LF bytes exactly match the preserved previous
review ZIP. They are now explicitly tracked, so the reported behavioral set can
be reproduced from the final commit. This was a review-packaging gap, not unrelated
source contamination. The raw provenance report records hashes and comparisons.

The existing dedicated venv actually runs **CPython 3.14.11**. Both ordinary and
isolated imports resolve to this worktree through its existing editable mapping.
Installed distributions match `uv.lock` versions (pip is a pre-existing unpinned
environment tool); `.python-version`, `uv.lock` and `pyproject.toml` are unchanged
from baseline. No interpreter, dependency or project installation was performed.
Earlier 3.14.10 statements remain historical evidence and are superseded for this
closure by the new qualification/provenance reports.

All 399 assertions from the Git-tracked checkpoint behavioral tests were retained,
verified by AST comparison. Positive setup fixtures now use original application
operation identities, actual trusted issuers and exact payloads. Rollback and
repeated replacement positives include real synthetic application/handover before
asserting completion. The two inherited ignored regression files remain unchanged.

## Review evidence and remaining limits

See `DM1_DM2_PUBLIC_MUTATION_INVARIANT_MATRIX.md` for the complete public boundary
and `DM1_DM2_FINAL_QUALIFICATION_REPORT.md` for exact final commands and counts.
Intermediate failed runs are retained alongside final raw results.

Legacy applying/unknown/failed configurations without trustworthy original intent
remain blocked after migration; the implementation deliberately does not infer
an original operation from their latest event. General historical rollback is not
implemented: only a new authorized version of the current typed payload is
supported, and uncertain credential/permission restoration is refused. An
interrupted credential retirement in confirming phase requires independent
reconciliation; no automatic cleanup or deletion retry is qualified.

Synthetic fixture issuer state is in memory. A process-exit test proves persisted
application intent blocks retry, while same-issuer service-restart tests qualify
exact evidence reconciliation. These do not prove production issuer recovery,
physical power-loss durability, real permission/credential applicability, native
provider behavior or external module integration. DM-3 through DM-8, publication,
integration, push and merge remain unauthorized. Independent review is the next gate.
