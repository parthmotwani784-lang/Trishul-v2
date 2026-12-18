# Dashboard V2 verification record

This record distinguishes executed checks from pending acceptance. Work began on
2026-12-18 from accepted synthetic-offline main `eb60f493d304a03419e8dfd3364adc8162a50f59`.

## Review environment

- Dedicated worktree: `C:/Users/motwa/Downloads/TradingProjects/TRISHUL-dashboard-v2`.
- Existing pinned CPython 3.14.11 interpreter:
  `C:/Users/motwa/Downloads/TradingProjects/TRISHUL-consolidated-offline/.foundation/r25-acceptance/Scripts/python.exe`.
- Existing Playwright Core:
  `C:/Users/motwa/AppData/Local/npm-cache/_npx/392752969e8c7430/node_modules/playwright-core`.
- Existing cached Chromium 1248. No browser package or dependency was installed.
- Fixture and runtime review servers bind to `127.0.0.1:8876` and `127.0.0.1:8877`.
- The review harness uses the accepted `test_a24_lifecycle.setup` fixture in an
  isolated directory, commits one approved synthetic entry, reconciles its full
  fill, and observes it through the existing `FixtureObserver`. The durable
  notification provider remains local. No historical archive is opened.

## Baseline browser checks — passed

Saved pre-redesign HTML was rendered from the standalone fixture and from the
existing runtime observer's actual synthetic committed execution evidence. Each
mode exercised all eleven original pages at 1920×1080, 1440×900, 1366×768 and
390×844: **88 page/viewport checks** in total. All target sections displayed;
there was no document-level horizontal overflow, page error, console error or
external request. Search hid unmatched rows, and keyboard focus moved to a
control. These checks establish baseline behavior; they are not proof that the
original interface met the requested operational design.

Screenshots and machine-readable results:

- [Standalone baseline](review/dashboard-v2/before/browser-results.json).
- [Runtime baseline](review/dashboard-v2/before-runtime/browser-results.json).

The runtime correctly reports unavailable balance/equity/history and shows an
account-level healthy Guardian state separately from unavailable process
telemetry. With the fixture clock idle, the existing observer correctly ages to
stale despite continuing HTTP refresh. This was preserved for review rather
than refreshing simulated trading evidence artificially.

## Tooling

`scripts/dashboard_v2_review.py` starts only dedicated review services and uses
an external `TRISHUL_DASHBOARD_TOKEN` with user `local-reviewer`. Create a file
named `stop` inside the selected `--root` to shut down that harness only.

```powershell
$env:TRISHUL_DASHBOARD_TOKEN = '<external-local-review-token>'
& '<pinned-python>' scripts/dashboard_v2_review.py --mode fixture --root .dashboard-v2/fixture --port 8876
& '<pinned-python>' scripts/dashboard_v2_review.py --mode runtime --root .dashboard-v2/runtime --port 8877
node scripts/dashboard_v2_browser.cjs http://127.0.0.1:8877/ docs/review/dashboard-v2/after-runtime '<existing-playwright-core-path>'
```

The browser harness blocks non-loopback requests and records any attempt as a
failure. It discovers pages from navigation and captures every page at all four
viewports. It does not depend on accepted runtime dependency changes.

## Final browser and HTTP checks — passed

Both review services were restarted after final unknown-state correction
`bf38958`, frontend commit `c822506` and bounded projection commit `e8fbcf2`.
The final source exposes fifteen pages in each
mode. All pages passed the same four viewports: **120 final page/viewport
checks**, in addition to the 88 baseline checks. No unexpected console/page
errors, external requests, hidden target section or document-level overflow
was observed. Deliberate refresh HTTP 503 is recorded as an expected injected
failure, not an unexpected console failure.

The browser additionally verified account selector isolation of cards and
aggregate visibility, table sorting, numeric financial sorting, ten-row
pagination and next/previous navigation, search, date exclusion, UTC display,
pause/resume, collapsed navigation, expandable evidence, chart range redraw,
manual refresh, retained evidence after an injected 503 (including after one
clock tick), and recovery on the next successful refresh. Pagination uses
browser-only synthetic cloned rows; these rows never enter a runtime store or
the screenshots.

HTTP checks rejected unauthenticated requests with 401, mutation methods
POST/PUT/PATCH/DELETE with 405, and attempted query-based account expansion
with 404. Responses preserve no-store and the restrictive CSP. These are
bounded functional checks, not a penetration test or production access audit.

Visual inspection found black filled SVG axes in the initial candidate; axes
were corrected to `fill:none`, followed by fresh captures. The final
[screenshot index](review/dashboard-v2/README.md) links every page in both modes
at desktop and narrow sizes, with the other two viewport captures alongside.

## Accepted unified launcher browser proof

The accepted unified launcher was additionally exercised directly through
`python -m trishul.offline --root .dashboard-v2/unified-cli/stores --config
.dashboard-v2/unified-cli/settings.json --watch`, using pinned Python 3.14.11,
current source, a separately provisioned accepted synthetic lifecycle fixture,
notifications enabled and `research_target=1`. This is a third service at
`http://127.0.0.1:8878/`, PID 12372; it supplements the review harness services.
See [provisioning and source evidence](DASHBOARD_V2_UNIFIED_PROBE.md).

All fifteen actual unified-launcher pages passed the four viewports and the
same browser interactions/HTTP checks: **60 additional page/viewport checks**,
bringing the final candidate total to **180** across three services. The real
local research child completed 1/1 with exit zero and a report digest. The
Dashboard displayed one authorized account, accepted/filled execution evidence
and two delivered local notifications. Balance/history remained unavailable.
The unchanged fixture clock correctly aged to stale. Account aliases and the
execution/notification sequences agreed with the runtime review harness; the
actual launcher additionally supplied the worker job evidence.

One test-harness selector initially matched both an outer report summary and
the nested full-digest summary. It was narrowed to the outer direct child,
then the complete unified browser pass was rerun. This was a tooling issue;
the nested report details remained available to users. No product code or
accepted contract changed for this supplemental verification.

Actual unified captures and results are linked in the screenshot index and in
[the machine-readable result](review/dashboard-v2/after-unified/browser-results.json).
The service uses the same private local review token and remains running for
owner inspection. Its supervisor shutdown is described in the unified probe
document; harness stop markers do not control this separate accepted CLI.

## Controlled local resource measurements

Each HTTP measurement used one reviewer, ten warmups followed by 200
alternating sequential HTML/API GETs (100 measured samples each). Responses
were fully consumed and disposed. The existing runtime observer refreshed
every two seconds. There was no execution writer workload in these HTTP-only
runs. CPU is the server's total processor-time delta, sampled by its exact
known PID; memory is Windows working set. No unrelated process was enumerated.
The HTTP/resource and contention runs used the `c822506` renderer with the
bounded projections; the subsequent `bf38958` notification-label/empty-gauge
correction was browser-tested but not separately performance-qualified.

| Mode | HTML p50 / p95 / max ms | API p50 / p95 / max ms | Server CPU seconds | Working set before / after bytes |
|---|---|---|---|---|
| Standalone fixture | 22.581 / 28.994 / 33.767 | 10.970 / 13.101 / 16.945 | 2.40625 | 60,420,096 / 62,062,592 |
| Synthetic runtime | 13.988 / 22.043 / 35.566 | 10.542 / 17.322 / 34.601 | 1.203125 | 82,018,304 / 82,026,496 |

Wall windows including client/browser startup were 5.806 s and 5.464 s,
respectively. The corresponding one-core CPU averages were 41.45% and 22.02%.
Maximum response sizes were fixture HTML 140,355/API 15,576 bytes and runtime
HTML 77,970/API 2,964 bytes. This short burst is much more frequent than the
normal 15/30/60-second refresh choices. It is not a long-duration memory leak
test. Raw per-request samples and resource records are linked in the screenshot
index. Host background load was uncontrolled; timings are local observations,
not SLOs or cross-platform performance guarantees.

## Same-store synthetic runtime contention probe

`--contention-probe` runs three matched one-account lifecycle pairs in
alternating idle/loaded order, with a fresh dedicated fixture directory per
trial. Each trial commits one accepted entry and ten cumulative fills ending
at quantity one. All mutations stay on one dedicated owner thread. Loaded
trials add one serial localhost reader (alternating HTML/API, capped at 1,000
requests) and an observer loop with a five-millisecond delay, reading the same
synthetic ledger. Monotonic start times in the raw evidence verify overlap.

All **66/66 synthetic operations committed** and all six final positions were
exactly one. The loaded trials completed 1,705 HTTP requests with zero request
errors and 169 observer refreshes. This small probe did observe contention:

| Pair | Idle lifecycle seconds | Loaded lifecycle seconds | Idle / loaded median operation ms | Loaded observer maximum ms |
|---|---|---|---|---|
| 1 | 1.165 | 3.162 | 93.585 / 285.959 | 1,133.201 |
| 2 | 1.498 | 3.727 | 124.248 / 313.172 | 909.481 |
| 3 | 2.103 | 3.100 | 148.625 / 259.328 | 1,178.396 |

Loaded whole-process CPU time was 5.125/6.297/5.391 seconds versus
1.109/1.250/1.266 seconds idle. The process includes the HTTP, observer and
owner threads. Before/after working-set samples across all six trials ranged
from 76,910,592 to 119,889,920 bytes. Trial state accumulates within one review
process, so this is not a steady-state memory bound. No missed or refused
operation occurred in this small fixture, but the aggressive monitoring load
measurably increased operation durations. Production resource isolation and
capacity remain unqualified. This is not P7.7 performance qualification,
durability proof, or evidence of unaffected production safety deadlines.

Raw evidence: [same-store probe](review/dashboard-v2/contention/contention.json).

```powershell
& '<pinned-python>' scripts/dashboard_v2_review.py --mode runtime --root .dashboard-v2/contention-new --port 0 --contention-probe
```

## Local access and shutdown

The final review services remain at `http://127.0.0.1:8876/` (fixture) and
`http://127.0.0.1:8877/` (runtime), user `local-reviewer`. A generated local
review token is stored only in ignored `.dashboard-v2/review.secret`; it is
not printed in reports, committed, or sent externally. Load it into the
external environment before startup:

```powershell
$env:TRISHUL_DASHBOARD_TOKEN = (Get-Content -LiteralPath .dashboard-v2/review.secret -Raw).Trim()
& '<pinned-python>' scripts/dashboard_v2_review.py --mode fixture --root .dashboard-v2/fixture-delivery --port 8876
& '<pinned-python>' scripts/dashboard_v2_review.py --mode runtime --root .dashboard-v2/runtime-delivery --port 8877
```

Current harness shutdown markers are `.dashboard-v2/fixture-delivery/stop` and
`.dashboard-v2/runtime-delivery/stop`. Creating each marker stops only its own
service and closes its local observer. For another run, choose a fresh root or
remove only that root's stop marker after shutdown; existing fixture stores
should not be overwritten or shared with other workstreams.

## Regression and hosted acceptance

The final local installed-wheel run on pinned CPython 3.14.11 passed **758
tests in 197.11 seconds**, followed by **187 frozen V11 tests in 5.33 seconds**.
Ruff format/lint, strict mypy on 171 source/script files, import boundaries,
installed dependency compatibility and all six installed schema checks
passed. The vetted bundle verified 25 wheel hashes and rejected an empty
wheelhouse as intended. Every acceptance subcommand recorded its expected
exit code (including that intentional rejection's code 1).

Two repeated builds had identical SHA-256:

```text
fca2d457d2c53b97246a0e7e5f52cd69f039fd055925fb1ed57915fda46da6dc
```

The fresh environment is `.foundation/d2-reviewed`. A separate isolated
interpreter check compared every installed Dashboard/offline Python source
against the final checkout and found exact canonical-newline equality.
Thus the tested installed wheel contains the final `bf38958` product source,
including the unknown-count/undefined-utilization correction. Subsequent
commits add documentation, screenshots and optional browser-tool corrections.

Acceptance invocation (the explicit final `exit` is recommended for future
Windows PowerShell captures):

```powershell
rtk proxy .foundation/d2-reviewed/Scripts/python.exe -I -B scripts/accept_foundation.py --uv C:/Users/motwa/Downloads/TradingProjects/TRISHUL-V2/.foundation/p25-review/.foundation/uv-0.13.14/uv.exe --bundle C:/Users/motwa/Downloads/TradingProjects/TRISHUL-consolidated-offline/.foundation/consolidated-bundle *> .dashboard-v2/acceptance-reviewed.log
exit $LASTEXITCODE
```

The recorded capture omitted that final shell line and the outer PowerShell
process reported 1 despite the checker recording every expected subcommand
result and no exception. A minimal stderr-only Python process independently
reproduced this capture behavior: implicit shell status 1, explicit native
exit propagation 0. Test counts above come from the real pytest summaries,
not from treating the outer wrapper status as a passing result.

The archived [complete acceptance output](review/dashboard-v2/acceptance-reviewed.txt)
retains the actual commands, checks, expected rejection and test outcomes.
Local offline flags were used; OS-level egress denial was not enabled for
this local run. The hosted workflow applies its existing Windows executable
egress rules and Ubuntu network namespace.

The initial incremental attempt built a wheel before the response-bound
changes landed, then reached seven newer bound assertions against that older
wheel: 750 passed, seven failed. That mixed-source attempt is not counted as
passing. A clean rebuild subsequently passed 757 tests plus 187 V11 tests;
the additional unknown-display edge-case assertion then raised the final
clean result to 758 plus 187. No test was removed, weakened or skipped to
obtain the passing results.

[Hosted source-head run 50226482908](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50226482908)
passed Windows 2025 and Ubuntu 24.04 at `4b2f7d0` before the final
unknown-display correction. **That earlier result is not exact-final-head
proof.** The latest [PR #27 checks](https://github.com/parthmotwani784-lang/Trishul-v2/pull/27/checks)
record the exact published review head; the completion report records the
final observed hosted outcome. No pending hosted gate is declared passed
by this document.

## Recommendation and remaining gates

Recommend this Dashboard-local candidate for independent **synthetic offline
review only**, subject to the exact-head hosted checks and owner acceptance.
The response/event bounds, account isolation, unknown-value handling and
observed browser behavior are supported by the recorded checks. Missing
upstream financial/research/feed/process/inventory contracts remain open as
listed in the evidence matrix. The measured contention slowdown prevents any
claim of qualified production resource isolation or unaffected safety
deadlines. This delivery neither accepts P7.7 performance nor promotes a
TRISHUL phase or production deployment.
