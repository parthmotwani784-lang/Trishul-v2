# Dashboard V2 review handoff

For the current compact frontend and active viewer directories, use the
2026-12-19 [simplification handoff](DASHBOARD_V2_FRONTEND_SIMPLIFICATION.md).
The backend and synthetic offline scope below remain unchanged; earlier
presentation screenshots and service IDs are historical observations.

This branch upgrades the accepted synthetic offline Dashboard for independent
owner review. It does not promote a TRISHUL phase or establish production
readiness. The evidence matrix separates runtime observations, synthetic
presentation fixtures, missing upstream contracts and owner-deferred work.

## Repository and deliverables

- Worktree: `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-dashboard-v2`
- Branch: `feature/dashboard-v2-professional-terminal`
- Accepted base: `eb60f493d304a03419e8dfd3364adc8162a50f59`
- Source milestones: `81e7a0a` audit; `6baa2ab` projections; `2ecf56b`
  projection-failure/history correctness; `e8fbcf2` response ceilings;
  `4c89a53` terminal; `8560734` design/evidence documentation;
  `c822506` chart-range and negative-value presentation; `4b2f7d0`
  review harnesses; `bf38958` unknown-count/utilization correction;
  `3c049d9` screenshot/performance evidence; `7d64d23` actual launcher probe.
- Draft [PR #27](https://github.com/parthmotwani784-lang/Trishul-v2/pull/27)
  targets main. Final reviewed head is recorded in the completion report and
  PR Checks; no merge is authorized.

Read [audit](DASHBOARD_V2_AUDIT.md), [design](DASHBOARD_V2_DESIGN.md),
[implementation](DASHBOARD_V2_IMPLEMENTATION.md),
[evidence matrix](DASHBOARD_V2_EVIDENCE_MATRIX.md) and
[test report](DASHBOARD_V2_TEST_REPORT.md).

## Local inspection

The two review services use only dedicated `.dashboard-v2/` runtime
directories, localhost ports 8876 and 8877, and an externally supplied
`TRISHUL_DASHBOARD_TOKEN`. Username is `local-reviewer`. The token is never
printed in the report or committed. Use the same external token for the
review harness and the browser authentication prompt.

- Standalone synthetic fixtures: <http://127.0.0.1:8876/>
- Synthetic A24 runtime evidence: <http://127.0.0.1:8877/>
- Actual unified offline launcher and completed local research:
  <http://127.0.0.1:8878/>. See the
  [exact launcher/provisioning/PID record](DASHBOARD_V2_UNIFIED_PROBE.md).

The retained harness directories are `.dashboard-v2/fixture-delivery` and
`.dashboard-v2/runtime-delivery`. Their stop markers are those directories'
`stop` files. A generated local review token is held only in ignored
`.dashboard-v2/review.secret`; read it locally when entering the browser's
Basic authentication prompt. Its value is intentionally absent from Git and
this report. The startup examples below use new directories to avoid sharing
or overwriting these retained fixture stores.

Run these commands from this dedicated worktree, in separate PowerShell
sessions, using fresh review directories. The pinned interpreter is provisioned
by the existing offline acceptance process; no new runtime dependency is added.

```powershell
$env:TRISHUL_DASHBOARD_TOKEN = '<your externally supplied local review token>'
rtk proxy .foundation/d2-reviewed/Scripts/python.exe -B scripts/dashboard_v2_review.py --mode fixture --root .dashboard-v2/owner-fixture --port 8876
```

```powershell
$env:TRISHUL_DASHBOARD_TOKEN = '<the same externally supplied local review token>'
rtk proxy .foundation/d2-reviewed/Scripts/python.exe -B scripts/dashboard_v2_review.py --mode runtime --root .dashboard-v2/owner-runtime --port 8877
```

The runtime harness provisions the existing accepted A24 synthetic fixture in
its selected directory, commits and reconciles one simulated fill, and starts
the accepted observer plus local durable notification processing. It then
monitors idle evidence every two seconds. It does not create real orders,
connect to a platform, scan historical archives or advance the fixture clock
to conceal stale trading evidence. Account financial balances/history remain
unavailable in this source. The standalone mode supplies labelled charts and
financial cards solely as deterministic presentation fixtures.

Stop only the chosen review service by creating its own stop marker:

```powershell
rtk proxy powershell -NoProfile -Command "New-Item -ItemType File -Path .dashboard-v2/owner-fixture/stop"
rtk proxy powershell -NoProfile -Command "New-Item -ItemType File -Path .dashboard-v2/owner-runtime/stop"
```

The actual retained service directories/PIDs and exact shutdown markers are
recorded in the test report. Do not use a general Python/process kill command.
If a port is already in use, stop only this task's matching service first or
choose a separate unused loopback port. Existing workstreams are untouched.

## Available pages and controls

Overview, System Workflow, Notifications, Accounts, Risk / Guardian, SHIVA,
Trade Journal, BRAHMA, VISHNU, Night Backtester, Prop Firm Simulator (reserved),
Firm Rules, Data Factory, System Health and Audit Logs.

Account selection narrows already authorized rows/cards/charts. It cannot
expand server authorization. Financial totals require complete compatible
currencies and portfolio scope. Tables provide search, column sorting and
10-row pages inside bounded source windows. Event date filters and individual
chart source-window selectors are distinct. Refresh is off/15/30/60 seconds,
with pause, manual refresh, a request timeout, overlap prevention and retained
last-known evidence after failure. Timestamps offer local and UTC views.

## Remaining evidence gates

Complete closed-trade P&L analytics, live-feed telemetry, full research report
candidate metrics, runtime financial histories, process resource histories,
archive period/integrity inventory and account-rule mapping need bounded
upstream read projections. The Dashboard does not modify core modules to
manufacture those contracts. Prop Firm Simulator integration remains
separately approved future work. Missing rules never imply permission.

The notification list contains only the latest 100 observer-owned lifecycle
events. Whole-history verification on a changed runtime generation remains an
upstream cost, so the Dashboard-specific workload does not qualify P7.7
latency/capacity, sustained ledger contention or production resource isolation.
Local Basic authentication is not production identity/TLS or durable access
audit. Historical data validation, physical durability, migration and all
existing production gates remain open.

## Safety and rollback

No live trading, broker/MT5 connectivity, production deployment, strategy
promotion, added trading authority, core risk/Guardian/SHIVA/A24 contract
changes, frozen V11 edits, dependency-pin changes, external notification
delivery, historical-archive changes, Prop Firm Simulator changes or merge
into main are part of this delivery. The only offline integration edit is the
existing monitoring observer's read projections.

Stop these task-owned services and restart the accepted baseline viewer from
its own compatible fixture stores to roll back presentation. Do not reset
another worktree or copy newer runtime stores into an older core version.
Owner review of the draft, evidence limitations and exact-head checks is the
next gate.
