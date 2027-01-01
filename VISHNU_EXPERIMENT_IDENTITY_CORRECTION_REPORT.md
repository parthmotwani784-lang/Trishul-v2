# VISHNU experiment identity correction

Resumed at `40426da` on `feature/vishnu-strategy-qualification`, in its existing
dedicated worktree. Authorized scope: V2 adapter identity correction, equivalent
omitted-input audit, checkpoint-isolation regressions and full offline
requalification. Frozen V11 remains `16150c3`; no frozen, Night Backtester,
TRISHUL runtime, dependency or risk-policy source is changed.

Local source/regression/evidence commit: `af062a1`. Documentation and the
regenerated verified package follow in a separate focused local commit.

## Reproduction and correction

`tests/vishnu/test_experiment_identity.py` executes real frozen research jobs
over a fixed 60-bar synthetic payload with two declared session holes. On
`40426da`, two successful jobs with identical bars, candidates, configuration
and job ID but different declared gap evidence produced the same experiment
identity. The jobs used separate disposable checkpoint roots to expose the
identity collision independently of checkpoint refusal. Existing frozen V11
already refused changed gaps at the same checkpoint; this guard was preserved.

The adapter now uses the versioned `vishnu.experiment.v2` identity payload:

- Gap evidence is revalidated, bounded to 64 unique spans and sorted by
  `(previous_at, next_at, reason)`. UTC endpoints and the supported reason are
  checked through the unchanged SessionGap contract. Untyped/forged/duplicate
  evidence is refused before checkpoint creation.
- The canonical UTC endpoint strings and reason are explicit identity inputs.
  The same canonical tuple is passed to ScreenWindow and the frozen job, so
  reordered equivalent evidence has both a stable identity and a resumable
  frozen checkpoint. No calendar truth is inferred from a declaration.
- Identity is computed after constructing the actual frozen ResearchJob and
  binds its resolved `to_record()` plan. Only routing job/window IDs are removed
  from that fresh record. The actual frozen job retains those IDs and its
  original checkpoint path and format.
- Ordered candidate digests, actual bar payload, requested configuration,
  seed and frozen imported-source provenance remain bound. Nonfinite identity
  JSON is rejected. Raw caller configuration is retained: numerically equivalent
  config spellings need not deduplicate into one identity.

## Equivalent omitted-input audit

| Input | Finding and treatment | Behavioral evidence |
|---|---|---|
| Gap evidence | Omitted from old identity | Changed declaration with identical bars/job changes identity |
| Gap ordering | Old frozen checkpoint digest depended on caller order | Canonical order is shared by identity and actual job; reordered same-job reopen resumes |
| Wrapper-supplied instrument/account defaults | Previously outside identity even though they affect economics | Actual frozen plan instrument/account digests now bound; controlled starting-balance perturbation changes identity |
| Resolved validation/economics | Old identity hashed requested config without the complete resolved job | Actual train/test/step, spread/fill/portfolio limit and decision start bound; every variable has a changed-input regression |
| Candidate count/order and full payload | Already bound through ordered digests and payload, audited again | Candidate-order and volume-payload changes get different identities |
| Market scope | Strategy digests already bind requested scope; instrument is SYNTH-only | Resolved window includes instrument/timeframe and dataset digest; economics include instrument digest |
| Fixed replay budget, higher sources, source ID and job schema | Previously outside explicit identity | Bound by the actual frozen plan (`max_replays=8`, empty higher sources, candidate_source_id, schema); payload-inspection regression checks their presence |
| Seed | Nonzero job seed remains unsupported and rejected | Existing unsupported-seed regressions rerun; direct digest utility is not execution authorization |
| Frozen implementation | Existing 19-module source pins retained | All provenance and research regressions rerun; protected-source diff remains empty |
| Job ID/checkpoint root | Storage routing, not economic experiment inputs | Different job IDs/roots preserve experiment identity; actual checkpoints still retain their own routing identities |

The controlled economic-default perturbation is an offline test of omitted
identity inputs, not a claim that in-process Python monkeypatching is a security
boundary or that any production account configuration has been approved.

## Checkpoint isolation

For the same job ID, changed gaps still raise the frozen engine's
`checkpoint plan or dataset identity mismatch`. Tests compare all original
`plan` and `outcome` rows before and after refusal, then reopen the original
valid job successfully. A separately named changed-gap job gets a separate
checkpoint and a different experiment identity and dataset digest. It leaves
the original checkpoint rows intact. No auto-reset, migration, deletion or
relaxation of frozen checkpoint checks was added.

Reordered equivalent gaps now resume the same original checkpoint with
`screening.resumed=True` and unchanged retained rows. This demonstrates both
identity canonicalization and checkpoint isolation behavior against real V11,
not only comparisons of standalone hash helper outputs.

## Executed qualification

Existing dedicated CPython **3.14.11**, unchanged locked dependencies. All
previous **353 source** and **123 installed-wheel** cases were rerun together
with **20 new regressions**:

| Check | Result |
|---|---|
| New regression suite before correction at 40426da | 6 failed, 14 passed |
| New regression suite after correction | 20 passed |
| Complete source selection | 373 passed (143 VISHNU plus 230 research/A24 registry/import-boundary cases) |
| Isolated installed-wheel VISHNU selection | 143 passed |
| Strict mypy | 19 VISHNU source files, no issues |
| Ruff | Passed |
| Exact locked versions / dependency / offline lock checks | Passed |
| Existing foundation/core/Data Factory boundaries | Passed |
| Offline wheel reproducibility | Two byte-identical wheels |
| Installed imports, CLI and same-checkpoint reopen | Passed |

Raw reproduction logs: `evidence/independent-review/experiment-identity-before.txt`
and `experiment-identity-after.txt`. Full current commands/results are in
`qualification.json` and adjacent logs. Earlier 353/123 logs remain available
through Git revision `40426da`; current logs record this rerun.

## Compatibility, review package and stop

Experiment identities change under the new schema, including jobs with no
gaps. Pre-correction identities and artifacts must not be relabeled as corrected
evidence; no approval/artifact migration was attempted. Frozen checkpoint files
and version remain unchanged. Pre-correction checkpoints whose gap order was
already canonical can reopen; differently ordered old plans may fail closed
and require a separately reviewed migration or a new explicitly named fixture.

The regenerated `TRISHUL_V2_VISHNU_Independent_Review.zip` includes corrected
source/tests, new reproduction logs, final qualification, reports, governing
documents and the qualified wheel. Per-member hashes/lengths/CRC, safe unique
paths, selected worktree byte equality, wheel hash and archive SHA-256 are checked.
Prior package bytes remain available at `40426da` in Git.

All prior owner and integration gates remain open: actual calendar/real-data
truth, frozen bar-open timing parity, complete prop-rule/daily/trailing fixtures,
trusted production reviewers, account scope, acceptance thresholds, authenticated
durable approvals, migration, production isolation and actual operational wiring.
No historical archive access, engine changes, activation, push, merge or
other-worktree source modification. Stop: final independent offline review.
