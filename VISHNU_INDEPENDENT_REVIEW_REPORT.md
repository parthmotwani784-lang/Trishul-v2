# VISHNU independent implementation review and offline qualification

> Current follow-up from `40426da`: corrected omitted session-gap and resolved-job
> inputs in experiment identity, with canonical checkpoint ordering and isolation
> tests. **373 source / 143 installed-wheel tests passed**, including every prior
> 353/123 case plus 20 new regressions. See
> [the focused correction report](VISHNU_EXPERIMENT_IDENTITY_CORRECTION_REPORT.md).
> Counts and commit references in the original review narrative below describe
> the earlier checkpoint; current raw logs and ZIP reflect the follow-up.

Date: 2026-12-27. Starting head: `cfe0303`, branch
`feature/vishnu-strategy-qualification`, existing dedicated VISHNU worktree.
This report supersedes the earlier implementation reports' unconditional PASS
and CPython deviation statements. Those documents and ZIPs remain historical evidence.

Implementation, regressions and raw qualification evidence are committed locally
at `9a0029f`. The following focused commit carries review documentation and the
verified package. No push or merge occurred. The live design manifest reflects
the current plan notice; original archived packages remain unchanged.

Result: the independently achievable synthetic offline review is complete.
V1–V6 defects were reproduced and corrected in VISHNU-owned code. V7–V8 local
fixture handover, checkpoint reopen, installed-package execution, immutable
review evidence and reporting were exercised. This is a recommendation for
owner review of the offline candidate, not phase promotion, full strategy
qualification, prop-firm certification or activation approval.

## Authorization, contracts and provenance

The current owner instruction authorizes this review, fixes, locked environment
provisioning, focused local commits and independently achievable V7–V8 offline
work. Governing blueprint, roadmap, status, decision register and migration policy
were read before implementation. No architecture, financial authority, dependency
pins or frozen implementation was changed. Scope: dataset/feature evidence,
research wrapper outputs, frozen provenance, partial rule compatibility,
artifact identity, research approval and synthetic review projections.

Baseline research is reused from this worktree. `scripts/pin_vishnu_engine.py`
reproduces VISHNU-owned SHA-256 pins from Git object `16150c3` for all 19 frozen
research Python modules, excluding tests. Imported module locations, including
installed-wheel modules, must match those pins. Arbitrary commit labels and
preexisting drift fail closed. No original Trishul or ROLEX source was ported.
Night Backtester's existing V11 adapter is reused unchanged; its orchestration,
providers, persistence and worktree remain separate.

## Reproduced defects and equivalent bypasses

| Area | Before | Correction and behavioral evidence |
|---|---|---|
| Dataset identity | Prices/volume, provenance and optional source bytes omitted from manifest identity | Complete payload, source provenance/hash and gap declarations bound into manifest; changed volume or provenance changes identity |
| Dataset classification | Omitting caller bytes allowed the same payload to change research/validation classification | Actual payload always registered as source identity; renames, changed optional bytes, missing timeframe labels and equivalent decimal formatting cannot evade classification in the corrected registry |
| Dataset integrity | Missing interior/boundary bars, mixed missing volume provenance and duplicate event with increasing availability could qualify | Bounded iterator consumption, supported intervals, explicit gap checks, complete declared boundaries, unique events and volume provenance checks; unknown calendar remains unverified |
| Feature semantics | Every indicator request silently computed generic mean features; guessed warmup could precede the actual first value | Exact frozen FeatureStream specification reused, real values and first availability checked, explicit warmup enforced; RSI/EMA/MACD/ADX/Ichimoku parity fixtures |
| Feature leakage | Dataset cutoff, payload and lineage incompletely bound | Fingerprint binds dataset metadata, actual bars and specification; future/scope/order input refused |
| Frozen provenance | Startup files were trusted as the freeze; caller could relabel commit; installed wheel searched a repository-relative directory | Git-derived 19-module manifest checked against actual imported files; preexisting drift and arbitrary labels rejected; installed package import paths verified |
| V11 job identity | Only first candidate bound; unsafe checkpoint job path, unsupported seed/config silently accepted | Ordered candidate digest list and bounded safe job identifiers; synthetic instrument/scope checks; unsupported seed and configuration rejected |
| Validation | Folds could evaluate the declared training partition; walk-forward wrapper discarded real folds | Decision boundary places first test at the declared validation start; full frozen walk-forward report retained |
| Screening | Direct wrapper allowed semantic duplicates | Shared semantic fingerprint rejects equivalent direct candidates; frozen lazy batching/checkpoint dedup regressions retained |
| Robustness | Fractional economic metrics could fail Decimal conversion; descriptive eligibility was labeled qualified | Exact Fraction-to-Decimal conversion under precision 80; eligible descriptive results remain UNVERIFIED pending independent policy review |
| Rule compatibility | Resolver limits were ignored; empty/malformed evidence could pass; passing one bound implied full compatibility | Strictest supplied/envelope/account bound applies; nonfinite/negative/malformed inputs fail closed; a passing maximum-drawdown bound is partial evidence only and full compatibility remains None |
| Artifacts | Mutable caller/get references could alter stored evidence; approval identity omitted from hash; declared hash unchecked | Snapshot copies on store/get, canonical hash includes approval identity, nonfinite JSON rejected, declared hash checked; identity conflicts preserved |
| Research approval | Unqualified artifacts, empty/bool scopes, mismatched rule/account evidence and future-dated approvals could pass; public record injection bypassed lifecycle | Qualified research state, trusted distinct reviewer, nonempty typed scope, matching per-account/rule evidence, aware time and current-time validation required; direct record injection refused; revocation history retained |
| Configuration/readiness | Negative windows/oversized rows/nonfinite costs/provider alias bypasses; readiness claimed provenance without checking | Bounds and finite values checked; local provider only; readiness checks actual source pins and marks drift unready |

Raw baseline reproduction: `evidence/independent-before.txt`: **23 failed,
68 passed** before product fixes. Additional independently reproduced bypasses:
`equivalent-bypasses-before.txt`: **4 failed, 46 passed**; and
`partial-evidence-before.txt`: **2 failed, 51 passed**. The former includes
numeric-format classification and bar-open timing assumptions. The timing
assumption is resolved by explicit fixture semantics and an unchanged-engine
refusal regression, not by changing V11. Additional bypass regressions extend
the same invariants; not every extension is claimed as a separately reproduced
baseline defect.

Original tests were retained. Three original test files were corrected for
stronger contracts: the provenance test now checks 19 pins; artifact fixtures
use an empty or correct self-hash and scoped rule evidence, and verify mutation
cannot corrupt retained snapshots; robustness tests require partial evidence to
remain unverified. No performance assertion or safety test was weakened.

## Qualification actually executed

Dedicated `.venv-vishnu`, existing CPython **3.14.11**, unchanged locked versions.
The environment was installed offline; final dependencies were reinstalled with
`uv export --frozen --all-groups` and `uv pip install --require-hashes` from local
wheels/cache. No new dependency, interpreter download or network compute.
`scripts/vishnu_environment.py` provides the same hash-required provisioning path.

`scripts/qualify_vishnu.py` records commands, exit statuses and outputs in
`evidence/independent-review/`. Final checks:

- **353 source tests passed**: all 123 VISHNU tests plus all research/backtesting
  regressions, A24 registry regressions and import-boundary contract tests.
- **123 installed-wheel VISHNU tests passed**, in a sandbox without source paths;
  isolated `-I` imports resolve VISHNU and research modules from site-packages.
- Strict mypy: **19 VISHNU source files**, no errors. Read-only baseline research
  exclusions remain as before; this is not a claim of strict typing for V11.
- Ruff passed for VISHNU, its tests and the review/provisioning/pin scripts.
- Every installed dependency version matched uv.lock; `uv pip check` and
  `uv lock --check --offline --python <dedicated-python>` passed.
- Foundation/core/Data Factory import-boundary checker passed unchanged.
- Two offline wheel builds under the same SOURCE_DATE_EPOCH were byte-identical.
  The actual wheel digest is in `wheel-sha256.txt`.
- Installed synthetic CLI ran and reopened its original checkpoints; fixture
  evidence and reports remained identical. Corrupt review evidence is refused
  without overwriting the original bytes.

These are Windows host observations. No Linux qualification, production
resource-isolation proof, power-loss durability, profitability or real-data
certification is claimed. The test suite is bounded synthetic work, not a heavy
benchmark or a throughput/latency acceptance run.

## V7–V8 independent work and hard boundaries

`python -I -m vishnu.offline --root <disposable-fixture>` performs a fixed
one-candidate, 60-bar SYNTH review. It binds dataset and exact feature identity,
checks V11 source provenance, reuses frozen research/checkpoint behavior, writes
content-addressed create-only JSON evidence and exposes readiness/dashboard
projections. It never requests approval or activation. No account or reviewer
is enrolled. Kaggle is optional and disabled. Night Backtester request/result
protocols and A24 proposal interfaces remain separate unavailable integrations.
Notification shapes are local evidence contracts; no provider delivery was run.

The fixture distinguishes abstract synthetic completed-event timestamps from
market bar-open timestamps. Explicit bar-open fixtures become available at
their close. Frozen `pipeline_v6.validate_completed_batch` refuses contiguous
bars with `left.available_at == right.event_at`. The refusal was reproduced
(`frozen-timing-limit.txt`) and is tested. Real-market timing parity requires
a separately authorized design/engine decision. VISHNU does not retimestamp
real market data or relax the frozen check.

Dataset `QUALIFIED` means synthetic payload integrity only; calendar coverage
is explicitly unverified. Screening eligibility is descriptive research
evidence. Robustness eligibility remains UNVERIFIED. Passing a supplied
maximum-drawdown envelope is not daily/trailing/full rule compatibility.
Research approval uses explicitly synthetic in-process trust fixtures, not
production authentication or evidence signing. Python private fields are not
a hostile-code security boundary. Approved research never authorizes broker
dispatch, A24 activation or financial admission.

Existing pre-correction fixture stores are not transparently migrated. One
reuse was refused after source-binding semantics changed
(`legacy-fixture-refused.txt`); its original files were retained. Qualification
uses a fresh wheel-digest-specific fixture and then reopens that same fixture.
Artifact hashes and feature fingerprints changed; old approvals must not be
reused across revisions. Mixed versions, durable approval persistence and
reviewed migration are open operational gates. The in-memory ArtifactStore
does not provide authenticated durable production approval storage.

## Remaining owner decisions and stop

See `VISHNU_REMAINING_INTEGRATION_GATES.md` and the corrected acceptance matrix.
No daily/trailing formulas, trusted production identities, permitted account
sets, acceptance thresholds or phase approvals were invented. Synthetic rule
limits, accounts and reviewer names in tests are fixtures only.

Stop: final independent offline review. No historical archive access, real
Kaggle execution, broker connectivity, strategy activation, frozen-engine
changes, heavy benchmark, push, merge or modifications in another worktree.
Owner review is the next gate; operational integration and phase promotion
require their own decisions.
