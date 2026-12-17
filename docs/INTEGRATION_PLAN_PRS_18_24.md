# Consolidated offline integration plan for PRs #18–#24

**Status on 2026-12-18** — Plan for owner review. The frozen A24 milestone is
`eabd61f7bcbd2d60b984b27ba1f9f8d462df913a`. Future corrections belong on
separate candidate branches after approval. Keep the reviewed source objects,
branch heads, draft status and existing phase gates. This plan authorizes no
engine development, merge, production promotion or live connectivity.

## Reviewed inputs and dependencies

| PR | Pinned branch and head | Dependency and review evidence |
| --- | --- | --- |
| [#18](https://github.com/parthmotwani784-lang/Trishul-v2/pull/18) | `phase-077-risk-state-redesign` at `d0e09a9` | Base `main@5f1c456`. P7.7, F1/F2 execution-safety corrections and the mandatory pre-production performance gate. Both hosted foundation jobs green. |
| [#19](https://github.com/parthmotwani784-lang/Trishul-v2/pull/19) | `research/backtesting-validation-factory` at `16150c3` | Base `main@5f1c456`. Canonical frozen V11 research job interface and shared feature/strategy source. Both hosted checks green. |
| [#20](https://github.com/parthmotwani784-lang/Trishul-v2/pull/20) | `phase-13-dashboard-foundation` at `c59dcc6` | Base `main@5f1c456`. Scoped, loopback read-only Dashboard and terminal. Can consume approved read models after core integration. Both hosted checks green. |
| [#21](https://github.com/parthmotwani784-lang/Trishul-v2/pull/21) | `feature/notification-system` at `05ef3ea`, implementation `02079f8` | PR targets main. Git merge base with A24 is `bb1a2bb`. GitHub reports conflicts and no PR checks. Its handoff reports 119 tests on Python 3.15.2. Treat that count as branch-reported evidence. |
| [#22](https://github.com/parthmotwani784-lang/Trishul-v2/pull/22) | `night-backtester` at `7031ee7`, implementation `69205d8` | PR targets main. Git merge base with A24 is `bb1a2bb`. Consumes frozen #19 by source pin. GitHub reports conflicts. The latest dedicated Windows/Linux jobs passed. The handoff records 117 full local passes plus two installed-wheel failures. |
| [#23](https://github.com/parthmotwani784-lang/Trishul-v2/pull/23) | `phase-08-shiva-offline` at `9cef4ff` | Direct Git stack on #18 at `d0e09a9`. Synthetic SHIVA. Both hosted foundation jobs green. |
| [#24](https://github.com/parthmotwani784-lang/Trishul-v2/pull/24) | `phase-a24-runtime-offline` at `eabd61f` | Direct Git stack on #23 at `9cef4ff`. Uses four byte-identical V11 sources from #19 without Git ancestry. Both hosted jobs passed 574 tests on CPython 3.14.11. |

The execution stack is **#18 → #23 → #24**. V11 is a source dependency of
**#19 → #22** and **#19 → #24**. Notifications and Dashboard enter through
event and read-model adapters. They have no dependency in the opposite direction.
[Exact A24 hosted run](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50150856219)

## Proposed integration sequence

1. With owner authorization, create a disposable offline candidate from
   `eabd61f`. Record the exact input objects and test the unchanged baseline.
   Reconfirm `main` before any later delivery review. Keep F1/F2, portfolio
   conservation, Guardian holds, reviewed protection and unknown-effect
   reconciliation in the regression set.
2. Review packaging and source provenance as a single change. Bring in the
   pinned V11 cold-path modules and the #22 orchestration adapter. Verify
   original job identity, outcome round-trip, completed-job deduplication and
   replay after interruption before exposing research reports to any viewer.
3. Prepare #21 corrections in their own reviewable change after approval. Wire
   an asynchronous consumer of committed synthetic events only after retry,
   delivery identity, backpressure and recovery tests pass.
4. Adopt #20 as an optional, scoped read-only viewer. Feed it bounded snapshots
   and explicit unknown/stale states. Expose Night Backtester and Notifications
   through read models after their individual gates pass.
5. Review the unified offline launcher as a distinct adapter change. Run the
   installed-wheel acceptance matrix and startup failure scenarios before
   requesting approval for any integration delivery. Keep each adapter
   independently disableable and record its evidence and rollback inputs.

## Packaging and source reconciliation

| Area | Observed conflict or gap | Proposed resolution and proof |
| --- | --- | --- |
| Distribution and discovery | #24 builds `trishul-v2` with four explicit top-level V11 modules. #22 replaces the project with `night-backtester` and discovers only `night_backtester*`, causing installed distribution checks to fail. | Keep `trishul-v2` and the pinned setuptools backend. Include `night_backtester` as a package and preserve the existing `trishul` package, data and module mappings. Verify `importlib.metadata`, both namespaces and intended resources from an installed wheel outside the checkout. |
| V11 imports | #24 bundles `research_factory`, `shared_features`, `strategy_v5` and `strategy_v6`. #22 discovers a sibling checkout, inserts its research directory in `sys.path` and loads modules by file path. | Inventory the complete #22 V11 dependency closure at `16150c3`. Keep one reviewed source for each module and one module identity per interpreter. Package or stage the pinned cold-path artifact explicitly. Test provenance hashes, installed imports without a sibling checkout and A24/V11 signal parity. Research compute remains outside the A24 process. |
| Runtime, deps and lock | #21's manifest drops DuckDB, PyArrow and tzdata, adds `aiofiles` and `aiosqlite`, and sets pytest async mode. #22 imports Typer without declaring it, and its targeted workflow requests `3.14` instead of the exact patch. Both inspected locks still describe `trishul-v2` and omit the newly required notification/CLI packages. | Preserve CPython 3.14.11, uv 0.13.14, the established scientific/runtime pins and platform markers. Review notification dependencies and the async-test harness, including `pytest-asyncio` if that harness is retained. For the CLI, prefer the existing standard-library argument parsing pattern or obtain explicit approval for a pinned Typer dependency. Regenerate one reviewed lock after the manifest is settled. Verify declared imports, wheel hashes, licenses, locked export and offline sync on both platforms. |
| Build, checks and shared files | Both older branches remove the foundation workflow's Linux LZMA-header step. #22 replaces root tooling settings and has generated reports under tracked `.night_backtester*` paths. `HANDOFF.md`, `scripts/check_boundaries.py` and workflow edits overlap. | Keep the A24 foundation workflow and network isolation. Extend only scoped dependency and import rules, then retain targeted cold-path jobs as supplemental checks. Review a path-level reconciliation before copying files. Keep generated state and reports outside the deliverable unless selected as intentional synthetic test fixtures. |

## Notification corrections before startup integration

Source review at `05ef3ea` confirmed three specific issues in
`services/dispatch.py` and `services/sqlite_persistence.py`. Retry-ready rows
are reset and dispatched without the pending path's atomic claim. The claim
projection omits persisted recipient status/provider fields. Exhaustion uses an
envelope-wide attempt count only when all recipients have failed or dead-lettered,
so mixed success and persistent failure lack a per-recipient bound.

- Keep SQLite atomic intake and deduplication. Use one transactional, expiring
  claim for initial and due retry work. Bind completion to the current claim,
  recover stale claims safely, and preserve the prior status if an attempt
  cannot be established. Test two competing workers and a crash at each
  claim, attempt and receipt boundary.
- Persist recipient-level attempt count, next due time, terminal outcome and
  stable delivery identity with the claim. Keep successful recipients out of
  retries, cap each retry schedule and make partial/dead-letter outcomes visible.
  Check empty or changed routing explicitly. Verify no resend after a recorded
  success with restart and races. An external provider would require its own
  idempotency or reconciliation evidence for the effect-before-receipt window.
- Preserve P0 priority and bypass of suppression and routine rate limits.
  Define finite reserved capacity and explicit overload visibility under
  sustained P0 load. Keep notifications outside trading/protection writes.
  A full queue, unavailable database or dispatcher crash must never delay a
  Guardian action. Use offline providers and a separate store in this candidate.
- Verify on pinned Windows/Linux with fresh files and copied fixture stores.
  Include atomic intake rollback, restart, partial recipient recovery, terminal
  retry limits, expiry, stale workers, provider failure and P0 saturation. The
  branch-reported 119 tests are a baseline, not combined acceptance.

## Unified offline startup and shutdown

Proposed launcher modes are core fixture replay, local research, notifications
and the loopback dashboard. A unified command can supervise selected modes
without coupling their state or readiness. Its default stays fixture-only. Use
explicit configuration with separate resolved paths for Guardian, feature/registry
state, notification outbox, and Night Backtester queue, research memory and
reports. No import-time worker startup, historical data discovery or network
provider activation.

| Order | Startup responsibility | Readiness and failure behavior |
| --- | --- | --- |
| 1 | Validate runtime, fixture root, schema compatibility, exact source pins, account scope and configured worker/storage ownership. | Mixed-version or unknown core storage prevents new entries. Expose the reason without exposing credentials or account identifiers. |
| 2 | Open the Guardian ledger and independent protective lane, then bind SHIVA to the same ledger. Supply the original immutable strategy definitions and run `DecisionEngine.recover()` for protected claims and ordered A24 history. | New entries stay held until reconciliation completes. An unknown prior effect is looked up or sent for reviewed reconciliation. Startup never resubmits it. Protective authority remains separately available. |
| 3 | Enable the synthetic feed and A24 evaluation after core readiness. Publish committed, redacted events and immutable read snapshots with account scope, source version, timestamp and freshness. | A stale or unavailable snapshot is explicit. A blocked or absent consumer cannot block this path, alter risk state or activate a strategy. |
| 4 | Start optional notification and V11 research workers separately and verify their own recovery. Start #20 with scoped credentials only on loopback and consume the published snapshots. | Research stays local with bounded resources and separate stores. Optional worker failure reports degradation. Dashboard stays read-only, and credentials stay outside command arguments, logs and generated reports. |

On shutdown, stop new entries and signal intake first. Keep reconciliation and
the independent protective path available while outstanding effects are resolved
or durably held. Stop optional services and release their resources on bounded
deadlines. Restart must read the persisted claims, not infer outcomes. Test
cold start, repeated start/stop, bind failure, interrupted startup, corrupt/gapped
history, stale and lost acknowledgements, kill with protection, protected exits
after upgrade, and stalled or absent optional workers.

## Decision and acceptance gates

- **Before implementation** — Owner approves the candidate branch, source
  packaging approach, dependency approvals, notification correction scope and
  offline supervision model. An authority, phase or deployment change requires
  the applicable approved decision record.
- **Before integration delivery review** — Compare frozen source and safety
  outputs, run reproducible installed-wheel Windows/Linux acceptance with
  pinned dependencies, and report each suite separately. Include clean-store
  and supported copied-store recovery. Unsupported mixed-version stores must
  fail closed. Prove rollback with a prior wheel and a compatible copied
  fixture store, then verify outstanding effects against original evidence.
- **Before any promotion** — P7.7 benchmark acceptance is open. Stage E was
  paused at 824/1,516 cells, and the interim run missed eligible-admission
  and latency targets. Preserve raw evidence and denominator definitions.
  Production resource isolation, real-data validation, physical durability,
  authenticated market and venue evidence, legacy-review migration and formal
  phase approvals remain separate gates. No automatic phase advance or merge.
  [P7.7 evidence and remaining gates](PROJECT_STATUS.md)
