
## VISHNU experiment identity correction from 40426da

Owner-authorized V2 adapter correction and offline requalification in the
existing dedicated feature/vishnu-strategy-qualification worktree. Acceptance:
changed gap evidence changes identity; canonical reordered evidence has stable
identity/resume; changed inputs cannot reuse original checkpoint rows; equivalent
omitted actual job inputs are audited; all 353/123 prior tests plus regressions
rerun on existing dedicated CPython 3.14.11. No architecture/risk/dependency or
frozen implementation changes authorized or made.

Changed product file: src/vishnu/adapters/v11_adapter.py. New behavioral tests:
tests/vishnu/test_experiment_identity.py. Canonical gaps (UTC endpoints/reason,
sorted unique spans, unchanged 64-item bound) now feed both experiment identity
and frozen ScreenWindow. Identity schema vishnu.experiment.v2 also binds the
actual frozen ResearchJob.to_record() plan, excluding routing job/window IDs.
This closes omitted economic defaults and resolved validation/budget/source
inputs as well as gap evidence. Job/checkpoint paths remain routing, not
economic identity; frozen checkpoint format and refusal checks are unchanged.

Reproduction: 6 failed / 14 passed before product correction; 20 passed after.
Two successful jobs with identical bars/config/job IDs but changed declarations
collided before; controlled account-default changes also collided. Canonical
reordered evidence now resumes original checkpoints. Same-job changed-gap
attempts are refused with unchanged retained plan/outcome rows; separately named
changed jobs have independent identities/dataset digests/checkpoints. Existing
frozen changed-input checkpoint refusal was already present and is preserved.

Tests actually run: 373 source tests passed (all prior 353 plus 20 new; 143
VISHNU and 230 research/A24 registry/import-boundary cases); 143 isolated
installed-wheel tests passed (all prior 123 plus 20 new). Strict mypy (19
VISHNU files), Ruff, locked installed versions, uv pip check, offline lock check,
existing boundaries, two identical offline wheels, installed imports, CLI and
same-checkpoint reopen passed. No source-suite cases were removed or weakened.
Raw new before/after evidence and refreshed complete qualification logs are in
evidence/independent-review/. Source pins/Git protected-scope checks are source
evidence, not real-market, authenticated-origin or durability proof.

Reports/HANDOFF/matrix/gates updated for the focused correction; packaging
records resume baseline 40426da. Existing complete review ZIP is regenerated
with per-member/qualified-wheel/archive integrity checks; prior ZIP bytes remain
available at 40426da in Git. Existing dependencies and toolchain reused.

Limitations: all new-schema IDs change, even without gaps; old artifacts must
not be relabeled. Pre-correction noncanonical gap checkpoints can fail closed;
no migration/reset/deletion or approval reuse is implemented. Prior calendar,
frozen real-bar timing, rule/drawdown, reviewer/account scope, policy thresholds,
production trust/persistence/isolation and integration gates remain unresolved.
No historical archive access, engine changes, activation, push, merge or other
worktree source modification. Local implementation commit carries this entry;
its exact hash is recorded in the subsequent package close-out. Next gate:
final independent offline owner review, with no phase promotion.
