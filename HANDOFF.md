# TRISHUL V2 offline integration handoff

## Current status - accepted synthetic offline baseline

The owner accepted [PR #25](https://github.com/parthmotwani784-lang/Trishul-v2/pull/25)
strictly for synthetic offline use on 2026-12-18. Main incorporated reviewed
head `39b5291fbb2cdb6403af311c8212004370708724` through merge commit
`f0458848003cc5e9404f9d78e1d18bd292673038`. Its first parent is the reviewed
base `5f1c456` and its tree matches the reviewed head. The frozen PR #18-#24
source references, canonical V11 at `16150c3`, Python 3.14.11 and dependency
pins were preserved. The Prop Firm Simulator remains an independent
workstream. Its worktree was untouched.

Windows 2025 and Ubuntu 24.04 each passed 739 installed-wheel tests and 187
frozen V11 tests on the reviewed PR head and again on the merge commit.
The matrix used pinned CPython 3.14.11 and also checked reproducible wheel
builds, installed schemas, Ruff, strict mypy and import boundaries.
[Reviewed head CI](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50166476154)
and [merge commit CI](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50168372015)
record the hosted evidence.

The baseline includes the P7.7 risk ledger and Guardian controls, SHIVA
simulated execution, the A24 signal-to-execution lifecycle and its protective
and reconciliation paths, frozen V11 research and Night Backtester, local
notification delivery and the scoped read-only Dashboard. A unified offline
launcher manages fixture startup, recovery, observability and shutdown. A24
keeps protective authority in Guardian and exit ownership with the original
strategy version.

Open acceptance gates cover P7.7 capacity and latency, historical data
provenance and validation, legacy and mixed-version migration and rollback,
authenticated market data, venue evidence and production Dashboard access,
physical durability, external notification idempotency and uncertain-effect
reconciliation, and production resource and process isolation. The fixture
checks qualify synthetic behavior. Live trading, real broker connectivity,
production deployment and strategy promotion remain outside the approval.

The next gate is owner selection and authorization of a bounded workstream.
The recommended order is P7.7 safety and performance evidence, then
historical-data validation and migration rehearsals, then durability,
external notification reconciliation and production isolation. Review
authentication and any later rollout separately.

The launcher reports a bitmask on normal completion. Bit 1 marks denied or
unresolved execution, bit 2 marks failed or pending auxiliary services, and
bit 4 marks monitor failure. Zero means the enabled checks completed. An
interrupt exits with 130 after cleanup. The flags are evidence for review,
and confer no execution or protective authority. Operational freshness and
notification lease time run independently of simulated trading time. See the
[PR #25 independent review](docs/PR25_INDEPENDENT_REVIEW.md) for findings,
evidence and the offline acceptance recommendation.

## Reviewed A24 milestone (historical)

[PR #24](https://github.com/parthmotwani784-lang/Trishul-v2/pull/24) is frozen at
`eabd61f7bcbd2d60b984b27ba1f9f8d462df913a` on
`phase-a24-runtime-offline`. The PR remains draft. It is stacked on SHIVA
PR #23 at `9cef4ff`, which uses P7.7 PR #18 at `d0e09a9`. The four shared
V11 sources match PR #19 at `16150c3`.

The completed synthetic path runs a frozen V11 signal through Guardian's
atomic protected reservation and SHIVA's durable fixture bracket. Exact fixture
witnesses must reconcile with the ledger before strategy position state changes.
Recovery replays feature, authorization, execution and reviewed exit evidence in
order. A lost acknowledgement is resolved against the original effect. Stop-loss,
take-profit and strategy-driven closes use Guardian's independently reviewed
reduction path. The original version retains position and exit ownership across
revocation and upgrade.

On pinned CPython 3.14.11, the hosted Windows 2025 and Ubuntu 24.04 jobs each
passed **574 installed-wheel tests**. The local Windows acceptance run also
passed all 574 tests. These runs covered reproducible wheels, strict typing,
import boundaries, schemas, partial and complete fills, cancellation, missing
or unknown evidence, lookup-only recovery, and original-version exits.
[Hosted acceptance run](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50150856219)

Recovery requires the original immutable strategy definition. The fixture
retains conservative ledger liability after a reviewed reduction. Existing
mixed-version store migration, real venue authentication, P7.7 performance,
physical durability and production resource-isolation gates remain open.
[Project status and prior evidence](docs/PROJECT_STATUS.md)

## Accepted consolidated offline baseline

The owner authorized implementation from `94d4f8c`. The integration branch was
`integration/consolidated-offline-18-24`. It inherits the reviewed risk,
SHIVA and A24 stack exactly once. It adds pinned V11 source and Night Backtester
from PRs #19/#22, durable notification corrections from #21 and the scoped
Dashboard from #20. The A24 engine and its financial authority paths are
inherited from the frozen stack. The consolidated integration adds an intake
shutdown switch to the A24 Decision Engine.

The wheel is still `trishul-v2`. It includes both package namespaces and
canonical frozen V11 modules. Night Backtester uses those installed modules
and has a standard-library CLI. The launcher runs optional V11 research in a
separate child with its own working directory, a bounded candidate count,
deadline and restricted environment. Dashboard and notification consumers
observe committed evidence on the cold path. They have no activation or
execution authority.

### Local startup

Run from the installed wheel using pinned CPython 3.14.11.

```text
python -m trishul.offline --help
python -m trishul.offline --root PATH --config SETTINGS.json --scenario STEPS.jsonl
python -m night_backtester.cli run --work-dir PATH --target 1
```

The offline launcher expects provisioned `risk.sqlite` and `registry.sqlite`
under the fixture root and reconstructs `features.sqlite` on first use.
`OfflineSettings` identifies offline accounts, trust, reviewers, frozen
fixture strategy bindings and the injected start time. Bindings require the
expected V11 configuration digest and approval in the existing registry.
`MarketStep` forwards an aligned completed bar and optional, manually supplied
`PolicyAdmission` per emitted signal. `FillStep` advances an already authorized
fixture order. The scenario has a bounded file size and step count. Reviewed
Guardian reductions retain their existing typed APIs and approval requirements.

Optional settings enable a local notification outbox, a separate research
process and the read-only Dashboard. Use `--watch` to keep the observers up.
The dashboard binds to loopback and reads an externally supplied
`TRISHUL_DASHBOARD_TOKEN`. The credential is scoped to configured display
aliases. The fixture's time advances from scenario steps. Stop intake first on
shutdown. Reconciliation and separately reviewed protection retain their
existing paths. Unknown effects need their original evidence.

### Operating scope and limitations

Notification retry state is fenced by an expiring SQLite claim. The worker
records a stable recipient attempt before calling the provider, persists results
per recipient, retries only due failures within the configured bounds and
explicitly dead-letters an unknown effect. P0 has finite reserved headroom.
The external provider idempotency and delivery reconciliation gate remains open.

The launcher supports the configured V11 fixture strategy family and
provisioned offline stores. It performs no live data discovery or automatic
strategy promotion. Research uses synthetic local datasets. The Dashboard
publishes bounded scoped execution and notification observations and local
research status. Production SLOs, host resource contention, legacy and
mixed-version migration, physical durability, venue/data authentication,
external notifications and production acceptance remain out of scope. P7.7
capacity and latency acceptance remain open.

Use the [integration plan](docs/INTEGRATION_PLAN_PRS_18_24.md) for source pins
and the [project status](docs/PROJECT_STATUS.md) for executed checks and remaining
gates. Roll back the baseline as a wheel plus a compatible fixture
store copy and reconcile outstanding original effects before resuming. The
frozen branches remain reproducible review anchors.

---

## Draft PR #26 synthetic offline replay

[PR #26](https://github.com/parthmotwani784-lang/Trishul-v2/pull/26) builds on
the accepted PR #25 offline baseline. The simulator consumes immutable
Data Factory quote partitions by receipt time. The canonical Data Factory
aggregator builds completed bid-side M1 bars for BRAHMA and A24. The
installed frozen V11 strategy runs through LiveRuntime, the shared feature
cache and Decision Engine. Risk Authority, Multi-Account Manager and
Guardian retain entry authority. SHIVA records the protected entry fill.
Guardian reviews a triggered reduction and reconciles its durable effect
before the simulator books realized P&L.

### Run and resume an offline fixture

Provision `risk.sqlite` and `registry.sqlite` in the run output directory
using the existing A24 synthetic authorities. The fixture needs an
approved frozen strategy per account, a managed session and opening
equity checkpoint, reviewed instrument and sizing evidence, a compatible
strategy risk profile and a Guardian policy. Set `authority_settings` in
the simulator JSON to the file containing the matching
`ReplayAuthoritySettings`. The installed-wheel fixture in
`tests/test_simulator_e2e.py` demonstrates provisioning with the canonical
A24 test helpers. `generate-config` emits a scenario configuration for
editing. Run against the CPython 3.14.11 wheel and a locked environment.

```text
python -I -m trishul.simulator.cli run --config CONFIG.json
python -I -m trishul.simulator.cli run --config CONFIG.json --max-events 8
python -I -m trishul.simulator.cli run --config CONFIG.json --resume CHECKPOINT.json.gz
```

Use a fresh output directory for a new run. For resume, retain the
checkpoint and its matching `risk.sqlite`, `registry.sqlite` and
`features.sqlite` together. The risk store contains Guardian, risk
reservations, SHIVA brackets and reviewed reconciliation. The checkpoint
validates these stores and the dataset versions before resuming and
preserves the cursor, unfinished bars, accounting, lifecycle and report
state. A24 rebuilds open position ownership from the original journal.
Use `--max-events` to stop at a completed replay boundary and explicitly
choose the emitted checkpoint to resume. A checkpoint paired with stores
that have advanced is refused.

### Verified fixture and review gate

The installed-wheel test uses five Parquet row groups, known take-profit
of USD 10, known stop-loss of USD 20, two distinct opening balances and
account-specific firm drawdown of USD 0 and USD 20. The profitable
account passes its one-step challenge and the other fails after its
drawdown breach. A separate process resumes with the loss position open
and reproduces the uninterrupted run's accounting, equity and lifecycle
history. The suite also checks empty input and stale checkpoint refusal.

The draft runs provisioned M1 replay with one approved strategy per
account and one reporting currency. Entry requires the exact reviewed
sizing and matching replay quote. Split same-price fills and single-account
lost acknowledgements use the canonical SHIVA reconciliation path.
Approved round-trip commission settles once per reconciled close.
Protected rejection, slippage, swaps, delayed acknowledgement, wider
fault scenarios, automated multi-phase progression, sparse reset-boundary
recovery and recovery with stores ahead of the checkpoint remain open. Historical
HistData processing was reported complete by the owner. This work used
synthetic data and did not exercise the archive. The next gate is
independent review of the draft and its
[hosted Windows and Ubuntu checks](https://github.com/parthmotwani784-lang/Trishul-v2/pull/26/checks).


The bounded replay fixture spans 2,048 synthetic partitions and two
instruments. It checks every expected quote and receipt across partition
and row-group boundaries, measures readers and Python allocations, and
restores the cursor without reopening completed files. The replay adapter
caps the catalog at 100,000 entries, live readers at 32, a decoded batch
at 512 rows per reader and the returned event batch at 10,000.
Excess overlapping receipt windows fail closed at the reader cap.

### Quote-specific admission selection

Each offline account can provide up to 256 additional PolicyAdmission templates in its authority settings. The simulator selects a unique template using the actual replay quote, side, sizing time, entry and stop. It checks the account session, firm binding, instrument and fixed cost basis against the original provisioned account. The Risk Authority continues to require the referenced profile to be independently reviewed and to match the sizing digest. Guardian retains its quote and freshness checks. The synthetic regression registers a second reviewed profile and tests exact selection and rejection. Existing settings retain their checkpoint identity when the additional list is empty.

The staged XAUUSD 2026-07-01 manifest e4e22f6632cd2d9f1271a26e7cd69d21d496ed5f373d68105c21e7887f87ba3b contains 322,061 rows and two source digests. Its Parquet checksum was verified read-only. No historical A24 execution or reconciled historical accounting was established in this task. A finite reviewed profile is needed for each distinct sizing digest, so archive-scale feasibility remains unmeasured.

### Admission selection review follow-up

The synthetic installed-wheel regression selects a separately provisioned alternate and verifies two protected authorizations, two reconciled exits and net trading P&L of USD -10. It covers account scope, duplicate matches, the 256-additional-admission boundary and rejection of changed authority settings on restart. A 10,000-quote read-only sample of staged XAUUSD 2026-07-01 identified one minute-boundary bid matching the previous completed bid bar, at 00:24:01 UTC. The earlier bar close and new bid were 4010.475 and the new ask was 4011.205. No historical reviewed signal or execution was established in this follow-up. The one-profile-per-distinct-sizing-digest design remains bounded at 256 additional admissions per account, and longer-run review workload is unmeasured.

Hosted run 50594206370, attempt 1, Ubuntu job 156114505576 failed the existing P7.7 burst/delete protective-status assertion. The captured job log did not emit the two status or reason values. Three serial local synthetic invocations each returned two committed guardian_protection_applied results. These observations do not identify the hosted failure's cause. Attempt 2 passed. Do not infer that the first failure was a fixture defect or an operational defect without its raw outcomes.

### Historical sizing review status

The verified staged XAUUSD 2026-07-01 partition has manifest e4e22f6632cd2d9f1271a26e7cd69d21d496ed5f373d68105c21e7887f87ba3b and Parquet digest 71a6e84724310d4489efd3171403007a073f17a14e3d5b6a135c7cd7d5b35881. Its 322,061 rows and two source digests match the recovery summary. The catalog was read only.

A diagnostic synthetic strategy with SMA period 3 and threshold 4100 generated a sell signal from the actual completed bid bar at 00:24:01 UTC. Its reference price and executable bid were 4010.475, and the ask was 4011.205. The threshold was selected for this diagnostic, so this is not evidence of an existing independently approved historical strategy or an authorized trade. No Risk Authority authorization, SHIVA fill or accounting event was produced by the diagnostic. The existing end-to-end fixture provisions synthetic-fx strategies and synthetic instrument valuation; it does not supply an already reviewed XAUUSD strategy, account-scoped valuation and exact quote-specific profile. A meaningful historical execution demonstration requires those reviewed fixture inputs or an explicitly agreed synthetic XAUUSD strategy specification and valuation. The matching quote alone cannot establish independently reviewed evidence. No archive-scale review throughput measurement was made.

### Lifecycle accounting correction

Lifecycle challenge fees now enter the configured account alias's accountant once on the purchase-to-evaluation transition. Returning from suspension does not charge the challenge fee again. Funded activation and payout flows use the same alias. Payout transition metadata is converted to Decimal before accounting. An installed-wheel test covers fee, suspension, funded activation, restored payout and profit share. This does not establish firm payout eligibility or real account economics. The proposed sizing-policy contract is documented in docs/adr/PROPOSED_SIMULATOR_SIZING_POLICY.md and is not approved or active. Historical execution and the reusable reviewed fixture factory remain open.

### Historical quote provisioning preparation

The provision_reviewed_quote helper accepts an existing offline admission, explicit quote-specific SizingInputs, StrategyProfile and externally supplied ReviewApproval. It verifies account, quote, instrument, profile and approval bindings, runs Risk Authority sizing and calls the existing Guardian ledger registration. It does not manufacture a review. Synthetic tests cover registration, price/time/account mismatch and the existing admission guards. This helper handles quote/profile provisioning for an already provisioned account. A complete historical enrollment and Guardian fixture factory is still open. The proposed synthetic XAUUSD inputs and owner/independent-review requirements are in docs/specifications/PROPOSED_XAUUSD_OFFLINE_FIXTURE.md. No historical trade has been accepted.

Lifecycle resume now preserves phase_started_at. Lifecycle history records the configured alias. When payout timing is not supplied, eligibility requires an explicit simulated as_of time and derives days from the latest payout or funded activation; missing timing fails closed. Frequency semantics remain a separate rule gate.

### Experimental sizing preview

The synthetic ExperimentalSizingPolicy preview compares explicit offline policy bounds against quote-specific SizingInputs and delegates arithmetic to Risk Authority size_position. It has no entry point from the simulator and grants no execution or reservation authority. The synthetic differential regression uses three prices under one proposed policy. Review registration, revisions, durable authorization, Guardian and SHIVA integration, broad adversarial testing and the historical fixture factory remain open. See docs/adr/PROPOSED_SIMULATOR_SIZING_POLICY.md.

### Reviewed experimental policy evidence

The disconnected experiment can persist a caller-reviewed synthetic policy with the existing GuardianLedger review transaction and read it after reopening. Exact requested quantity is now passed to the reference sizing function and checked against margin and volume-step rounding. This is not yet an experimental protected-execution integration. The original protected reservation transaction has no policy-evidence binding hook, and the experiment cannot authorize orders. The existing exact-digest authorization remains the reference. The XAUUSD fixture factory and historical protected execution remain open.

### Experimental policy integrity

ExperimentalSizingPolicy now validates offline scope, stop ordering, nonnegative fee and slippage limits, and UTC revocation timing before review registration. The targeted installed-wheel policy tests passed. The experimental policy remains non-authorizing: durable revision and revocation state, an atomic policy-to-reservation binding, protected execution, and its recovery tests remain unfinished. Existing exact-digest authorization remains in use.

### Test-only protected policy fence

The subsequent isolated fixture adds a private transaction hook around the existing protected reservation. The synthetic fixture registers an independently reviewed policy and a separately reviewed revocation in the same Guardian ledger; the policy fence checks scope, exact sizing and revocation inside the reservation transaction and binds its digest and full admission to the original intent. Canonical Risk Authority, exact-profile, Guardian and SHIVA checks still run. The fixture rejects a second revision for a policy identity; succession is not implemented. The production simulator does not invoke the test-only policy route.

The two-quote fixture uses one synthetic reviewed policy and two separately reviewed exact profiles. Strategy-generated orders at 100 and 100.1 both fill with protected brackets. The first receives a Guardian protective reduction and reconciliation before the second; a reviewed Guardian reset follows the intervening evidence expiry. A separate test recovers a lost entry acknowledgement, fills the position, executes a Guardian protective reduction, reconciles it and recovers a flat position. Rejection, duplicate identity, revocation race and pre-commit rollback tests exercise the fence. These synthetic review roles are not real-world strategy approval.

The fixture also replays the reconciled lifecycle through the existing simulator position reconstruction and records its resulting synthetic P&L of -10 USD in the existing accountant. This assumes the recorded protective trigger quote of 99 is the settlement price for the entry at 100; the protective receipt records reduced quantity but does not attest a fill price. The accounting call is exercised explicitly by the test, not by a complete simulator run. After the reduction the original reservation still has 10 USD committed risk; protective reconciliation does not release that liability. Independent execution-price, liability settlement and end-to-end cash-accounting reconciliation remain open. The second position remains open in the two-quote test. The tests do not establish shared-portfolio contention or separate-process policy recovery. This is not a scalable reviewed-policy authorization: per-quote exact reviewed profiles remain mandatory. See the proposed sizing-policy ADR for contract and rollback details.

Local acceptance used CPython 3.14.11 and the locked wheel bundle: 848 installed-wheel tests and 187 frozen V11 tests passed, together with reproducible wheel builds, schema checks, Ruff, strict mypy and import boundaries. The later expanded experimental fixture was rerun against that installed wheel: 13 tests passed. Hosted acceptance must be checked on the pushed head.

### Synthetic close-fill evidence (settlement remains open)

The deterministic Guardian fixture adapter can optionally persist actual simulated close price, quantity, remaining quantity, commission, currency, execution identity and Guardian intent in the same transaction as the protective outcome. Eight synthetic cases cover full and partial fills with and without lost acknowledgement, invalid economic inputs, database reopen and reviewed exposure reconciliation. A separate process reads and hashes one persisted fill; it does not perform process-restart reconciliation. The trigger is 99 while the simulated execution is 98.5, proving they are distinct. Both cases preserve the original 10 USD committed liability. This is not an atomic liability settlement or automatic cash/drawdown accounting; no liability has been released. A24 reconstruction still exposes the trigger quote; the simulator now refuses to account an exit with an opted-in close-fill record until settlement exists. Legacy replay without this evidence remains unvalidated for slippage. The outstanding transactional invariants and rollback are described in the sizing-policy ADR.

On code commit `2feb7ff`, pinned Python 3.14.11 locked-bundle local acceptance passed 858 installed-wheel tests and 187 frozen V11 tests, Ruff, strict mypy, import boundaries, schemas and reproducible builds. Hosted Windows and Ubuntu acceptance passed in run 50634893015. This validates the evidence and refusal behavior, not the still-unimplemented settlement milestone.

### Test-only liability transition

The isolated settlement fixture now verifies a reconciled close and single terminal entry fill in the existing ledger transaction, applies reference residual-risk rounding, updates the account and portfolio totals and writes immutable net accounting evidence. It holds the full portfolio and blocks generic reset because authoritative equity and exposure have not been advanced. Full and partial synthetic closes at 98.5 and 101.5, with a 99 trigger and 0.5 commission, exercise positive and negative results, duplicate handling, pre-commit failure, reopen and separate-process evidence reading. A fresh fixture accountant is reconstructed from the event rather than manually populated in the test.

This is confined to a temporary test ledger; it is not connected to the simulator runtime. Multiple entry fills, ordinary exits, shared-portfolio concurrency, real process-restart reconciliation, drawdown checkpoint charging and safe subsequent admission remain open. The full portfolio remains held indefinitely in this experiment. No canonical financial semantics or exact-digest authorization were changed. See the proposed ADR for transaction details and rollback.

Pinned Python 3.14.11 local locked-bundle acceptance passed 862 installed-wheel tests, 187 frozen V11 tests, Ruff, strict mypy, import boundaries, schemas and reproducible builds. The later entry-report replay assertion passed in the 12-case focused suite. Hosted acceptance is tracked on the draft PR.

### Flat-account post-settlement clearance

The test-only continuation can now publish a fully closed synthetic settlement through the existing equity checkpoint authority after a fresh, independently paired flat exposure snapshot. It then prepares a clearance bound to the settlement, exact checkpoint and refreshed exposures, Guardian state, balances and admission versions. The existing reset-blocking trigger still fences generic reset until those bindings match; the existing independently reviewed risk and Guardian resets remain required. Unrelated policy holds and Guardian kills are preserved. Partial positions and shared portfolios remain fenced.

The fixture demonstrates a 100 entry, 98.5 exit and 0.5 commission yielding -15.5 USD, a 15.5 overall drawdown, and a subsequently admitted frozen-strategy signal against updated account evidence. An exit at 1 yields -990.5 USD; the checkpoint latches and Guardian rejects the next signal as `guardian_breach`. Tests also cover replay, interruption before equity publication, stale exposure and changed Guardian state. A test-only coordinator drives flat-account exposure refresh, equity publication, clearance and reviewed risk reset after a lost acknowledgement; the subsequent-signal test separately drives these phases and Guardian reset. This is not integrated into the simulator runtime. Daily and trailing drawdown scenarios, partial-position marks, multiple entry fills, ordinary exits, shared-portfolio concurrency and separate-process publication recovery remain open. The current settlement milestone is therefore not fully qualified.

The publisher currently supports one settlement event per fixture account. Its exposure precheck and equity append use separate transactions; the hold stays in place across them, but concurrent changes between the stages remain unqualified. A state-version change after clearance is tested to block reset.

The settlement fixture now accepts multiple contiguous, independently reconciled entry fills at the same price and binds their ordered identities; one partial-close case exercises two entry fills. Mixed-price entry cost basis remains unsupported, as does publication while a position remains open.

A separate process now reopens a fixture ledger after equity publication and before clearance, verifies that equity publication replays and reconstructs the same -15.5 USD accounting event. It does not yet resume Guardian reset or a subsequent order in that process.

One full-close fixture also uses an actual frozen-strategy close signal through the existing separately reviewed Guardian reduction path rather than a bracket trigger. It settles from the synthetic close-fill evidence; a separate ordinary SHIVA close-order path remains unqualified.

### Repeated disposable-fixture settlement

The experimental settlement logic now lives in `trishul.simulator.experimental_settlement` and requires explicit opt-in on a system-temporary ledger with synthetic trust actors. It is disabled by default and is not connected to the simulator orchestrator. A durable publication journal permits later distinct settlements while requiring prior events to be published; old stricter fixture triggers are not migrated. Equity append now supports a private version-and-expiry fence for the experiment, checked inside the existing authority transaction. A changed account version between exposure validation and append is rejected with the hold intact.

The fixture completes two manually driven synthetic trades with separately durable publications and net P&L of -15.5 and -11.5 USD; reconstructed accounting and overall drawdown equal -27 and 27 USD. The coordinator drives the second publication, and an earlier event replays without another charge. This is not the requested three-trade simulator runtime. Mixed-price fills, partial-position accounting, daily and trailing drawdown, shared portfolios, and full process-restart recovery remain open. See the ADR for constraints and rollback.

Pinned local locked-bundle acceptance passed 866 installed-wheel tests, 187 frozen V11 tests, Ruff, strict mypy, import boundaries, schemas and reproducible wheel builds. The later coordinator changes passed all 16 targeted cases against the installed wheel. Hosted acceptance is tracked on the draft PR.

### Opt-in repeated simulator cycles

The disposable synthetic simulator orchestrator now drives protected entries, actual simulated protective fills, reconciliation, settlement, equity publication and reviewed risk and Guardian resets automatically. A bounded three-trade fixture uses three exact reviewed profiles, one account, partial entry fills, 0.1 adverse exit slippage and 1 USD commission per trade. It records three completed trades, 24 USD net and three durable settlement publications with zero committed reservation liability. The earlier statements that the experiment is not connected to the orchestrator describe the prior revision. This is an explicitly enabled, temporary-ledger experiment; checkpoint resume is refused. Mixed-price entry cost basis, partial-position equity, daily and trailing drawdown, shared portfolios, concurrency and end-to-end process restart remain unqualified. No historical execution or production adoption is claimed. Pinned Python 3.14.11 locked-bundle acceptance passed: 870 installed-wheel tests, 187 frozen V11 tests, Ruff, strict mypy, import boundaries, schema checks and reproducible wheel builds. Hosted acceptance remains pending.

### Exact-store experimental checkpoint recovery (implemented)

The disposable single-account experimental runtime now recovers when authoritative
stores have advanced beyond the saved simulator checkpoint. The orchestrator
binds the in-flight market event and predecessor checkpoint to permitted
authority transitions, reconstructs and validates the interrupted event,
accounting state and replay cursor before intake resumes, and supports
separate-process crashes after settlement, equity publication, clearance and
Guardian reset with safe continuation or explicit fail-closed results.

`_restore()` now calls `_recover_advanced_stores()` when store digests exceed
the checkpoint digest instead of failing closed. `_recover_advanced_stores()`
completes pending settlement chains via settle->publish_equity->
prepare_clearance->control_guardian, rebuilds the accountant from cash flow
events, records trades in the reporter, tracks trading days and slippage, and
deduplicates recovered trade IDs. `_recovery_tick()` builds a synthetic Tick
from the last stored settlement event's timestamp. `_tick()` admission path
checks `self._recovered_trade_ids` to prevent duplicate recovery on replay.
Recovery is fail-closed when stores lack the checkpoint's trade IDs or when
a store event has no matching durable intent.

A separate-process test forces process exit immediately after each committed
settlement, equity publication, clearance and Guardian reset. After each
boundary crash, the orchestrator recovers from the advanced stores (returncode
0) and verifies trades/report match expected values. Changed slippage and
reuse after durable stores advance are rejected. The exact-digest fence
remains for clean boundaries; crash-boundary recovery is now qualified at all
four boundaries.

Local Python 3.14.11 locked-bundle acceptance passed 871 installed-wheel
tests and 187 frozen V11 tests, Ruff, strict mypy, import boundaries, schemas
and reproducible builds. Hosted acceptance is pending. Shared portfolios,
partial-position equity, daily/trailing drawdown and historical execution
remain open.

### Interrupted publication recovery (implemented)

A separate-process synthetic test forces process exit immediately after each
committed settlement, equity publication, clearance and Guardian reset. After
each crash, the orchestrator recovers from the advanced stores rather than
rejecting the checkpoint. The test verifies each trade has 8 USD net P&L, 1
USD commission and 1 USD slippage, with 24 USD total net and 3 USD total
slippage, across all four boundaries. The durable risk-store digest remains
consistent and exactly one settlement persists per interrupted trade.

Pinned Python 3.14.11 locked-bundle local acceptance passed all relevant
tests, Ruff, strict mypy, import boundaries, schema checks and reproducible
builds. Hosted checks are pending. Advanced-store continuation is now
implemented; all four interrupted boundaries support safe continuation.
Shared portfolios, partial-position equity, daily/trailing drawdown and
historical execution remain open.
