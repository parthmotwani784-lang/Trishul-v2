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

P7.7 performance branch starts at eb60f493. The first focused comparison removes
one redundant eligibility read in the same transaction and skips ordering a
single account. The benchmark now writes each maintenance feed once with the
checkpoint event time. See PROJECT_STATUS.md and docs/research/phase-07-7-closure.
The next gate is matched qualification including protective and restart workloads.

At c6ce238, matched one-account maintenance admitted 0/2 eligible offers on
each revision; five-account shared burst admitted 4/10 before and 3/10 after.
Keep qualification paused at the focused gate. Any proposal to rebind an
in-flight offer to successor Guardian evidence requires a reviewed authority
contract. Test scheduling alternatives against original offers and retain
maintenance arrival, completion and protective waits in any comparison.

The final runtime candidate b520d62 reduced successful focused admission to
91 SELECTs, with unchanged writes, and committed 4/10 eligible shared offers.
The raw cells, runnable cost probe and remaining gates are in PROJECT_STATUS.md.

Maintenance follow-up at runtime commit 554bdff. Harmless Guardian refreshes
now allow one locked reevaluation of the unchanged independent offer.
Material updates and incomplete exposure still veto. The 1/5/10-account
evidence did not qualify the admission gate. The next decision is how to
publish a complete portfolio evidence cut while bounding writer hold time.
See docs/research/phase-07-7-maintenance/REPORT.md and draft PR #28.

The opt-in complete portfolio publication experiment is on draft PR #28.
On the matched workload it traded intermediate-state refusals for more
original-offer Guardian vetoes and lengthened protective queue times.
The 1/5/10-account and paced results are in
docs/research/phase-07-7-publication/REPORT.md. Keep the full matrix paused.
The next review concerns offer timing relative to a durable complete cut.
---

### 2026-12-19 Phase 7.7 Performance Closure diagnostic research takeover

**Authorization**: Owner brief (pasted content id 1109) - took over from Codex at branch feature/p77-performance-closure commit e955215 (draft PR #28). Branch HEAD remains at e955215, no subsequent commits.

**Workstream**: Phase 7.7 Performance Closure - Tasks 1-7 complete as isolated diagnostic research. All deliverables under docs/research/phase-07-7-closure/:

1. **REUSE_MATRIX.md** - 10 existing components audited against expert recommendations A-F. All recommendations A-F have matching existing capabilities with documented defects. No duplicate modules needed.

2. **ROOT_CAUSE_REPORT.md** + root_cause_experiments.py - Four controlled experiments designed. Existing diagnostics already prove: peer admissions invalidate offers via guardian_evidence_changed; maintenance publication independently causes invalidation; singleton 0/6 caused by fixture clock desync (checkpoint 12:00:02 vs exposure 12:00:00); principal problem is combination of evidence binding + revision changes + transaction duration + contention + scheduling + serialization.

3. **LATENCY_BREAKDOWN.md** - P1: 68 SELECTs/19 mutations per successful offer; hot paths _refresh (19-34ms), _prepare_account (13-25ms), record_digest (7-8ms). P2: individual 11/15 vs group 3/15 (prepared_state_unavailable). P3: lease boundary 119s/120s.

4. **SHADOW_GUARDIAN_CONTRACT.md** - Proposed non-authorizing shadow evaluation, 10-category safety classification, freshness/materiality contract. NOT activated - for independent review only.

5. **TRANSACTION_SCHEDULER_RESEARCH.md** - Savepoint group commit proposal, batch preflight revision snapshotting, lane cache invalidation on maintenance, continuous saturation testing design.

6. **GUARDIAN_PARTITIONING_RESEARCH.md** - Logical domains by shared-limit relationships (portfolio_id). Configurations: 1x100, 2x50, 4x25, 10x10, dynamic. Single canonical Guardian retained.

7. **BENCHMARK_PLAN.md** - 10 cells x 5 reps = 50 focused runs. Full 1,536 factorial deferred.

**Key findings**:
- Atomic publication worsens shared admission (5/25 vs 15/25 at 5 accounts; 5/50 vs 35/50 at 10 accounts)
- Batch preflight reads incomplete revisions - prepared_state_unavailable under maintenance
- Lane-locked PreparedAccounts cache stale on maintenance publication
- 5-transaction commit boundary leaves half-pair states visible
- Single-account latency dominated by _refresh/_prepare_account, not Guardian
- Fixture clock desync creates artificial guardian_hold

**Acceptance targets unchanged**: >=99% eligible, single p95 <=20ms, 100-account <=500ms, bounded starvation, exact conservation, no duplicates, durable recovery.

**Restrictions observed**: SQLite, Python 3.14.11, frozen V11, no new deps/PostgreSQL/Rust/cloud/broker, no Guardian semantic changes, no test weakening, no PR #26/#27 mods, PR #28 only.

**Next steps (pending owner review)**:
1. Run Task 2 experiments (root_cause_experiments.py) once Python 3.14.10 available
2. Implement PolicyLedger.savepoint_group_commit()
3. Invalidate lane cache on maintenance publication
4. Extend batch preflight to full revision snapshot
5. Execute focused benchmark plan (50 runs)
6. Push verified changes to draft PR #28

**No phase promotion. All gates remain open.**