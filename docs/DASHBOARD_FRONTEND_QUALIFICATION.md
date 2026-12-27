# TRISHUL V2 dashboard frontend qualification

28 December 2026 · Windows synthetic offline candidate for independent review

The worktree is `TRISHUL-V2-dashboard-frontend` on
`feature/dashboard-frontend-refinement`. The starting point
`c2cfc75de5c1a0334a17e2a0556bd48f174dded3` records the accepted DM-8 freeze
`3706548c105b13d45f3e4928fabf95d563191bb5`. The frontend candidate is
`2f907057a230d86f54818c3564c363701dbd86a0`, including implementation
`54fc0ed9f21e9a34b4fec23dc34fef276ac62414`. This is the authorized
Phase 13 frontend refinement within the DM-8 offline scope.

## Existing surfaces and treatment

| Source at the DM-8 checkpoint | Treatment |
| --- | --- |
| `dashboard/terminal.py`, `models.py`, `service.py` and `synthetic.py` | Refined the existing terminal renderer, view navigation, search, freshness indicators and snapshot charts. The source and scope service continue to supply the existing projections. |
| `management_ui/page.py`, `client.py` and `module_client.py` | Applied shared theme tokens and denser layouts to onboarding, account detail and the existing module workspace. The shared browser state map now renders `superseded` as **Superseded**. |
| `management_ui/modules.py`, registry routes and delegate routes | Reused the grant-filtered DM module catalog, scoped account selection, bounded audit, typed previews and the disabled offline RulesWatcher registration workflow. |
| `management_ui/unified.py` and `launcher_client.py` | Reused the loopback HTTPS shell, CSP and sandboxed monitoring frame. The frame receives the public theme choice from its parent. Launcher continues to surface scoped diagnostics, inert start and stop, and original receipts through the existing routes. |
| `tests/integration/management_ui` and `tests/unit/test_dashboard.py` | Extended the existing Chromium harness and added a scoped renderer regression for stale data and unavailable exposure. |

Source review covered the presentation diff and its callers. The candidate
changes seven presentation modules and three test files. Existing snapshot
schemas, API and command contracts, access checks, credential custody,
receipt recovery, protection policies, configuration lifecycle, domain
implementations and dependency pins are preserved.

## Data shown in the workspace

- **Overview and Accounts** show scoped equity, balance, net and realized P&L,
  floating equity delta, available margin, exposure, Guardian state, freshness
  and provenance. The embedded single-account overview identifies the alias on
  its account cards. Aggregate cards use the existing portfolio availability
  and same-currency checks.
- **Risk and Guardian** show projected drawdown loss, limits and breach flags.
  The bar is bounded to the visual scale and the displayed percentage retains
  over-limit values. The current equity and balance chart uses a common scale
  within each account. Historical equity and drawdown series are unavailable.
- **Execution and reconciliation** show the projected SHIVA status, timing,
  acknowledgement and source. Missing timing and scoped-out portfolio
  exposure stay unknown.
- **Modules** include the 11 existing grant-filtered configuration views for
  Multi-Account Manager, Risk Authority, Account Guardian, SHIVA, RulesWatcher,
  Data Factory, Night Backtester, Notifications, BRAHMA, VISHNU and Prop Firm
  Simulator. Monitoring reuses the projected research, job, firm, coverage,
  system and audit data. Additional monitoring views identify unavailable
  projections for the Decision Engine, Live Strategy Runtime, Shared Feature
  Factory, Validation Factory, Notifications and the simulator.
- **Management and Launcher** use their existing authority and action
  projections. The configuration view shows desired v2 and applied v1 in the
  superseded fixture. Notifications offers its typed policy preview with
  unavailable delivery health. Launcher operates the inert profile.

The presentation supports System, Dark and Light. The unified shell keeps the
selection as the operator moves between its views. Full shell reload starts
from the system preference. Wide tables and the monitoring navigation strip
scroll within their containers at narrow widths.

## Qualification

The test runtime was standard CPython **3.14.11** on Windows. A local copy of
the existing qualified environment resolved the editable package from this
worktree. Chromium **159.0.8154.113** used a disposable profile, generated
loopback TLS assets and the existing synthetic principals and fixtures.

| Check | Result |
| --- | --- |
| Frozen DM-8 source regression set plus renderer case | 719 passed. All 718 frozen case IDs matched, with one added case and zero missing. |
| Affected dashboard, management UI and workspace subset | 37 passed at the first frontend commit. |
| Chromium integrated frontend | Passed synchronized Dark and Light, desktop and mobile containment, scoped amounts, link activation and heading focus, matching and empty filters, unavailable module and execution views, version evidence after reload, and inert diagnostics, start and stop. |
| Chromium management workflows | Passed onboarding and credential redaction, all 11 module selections, Notifications preview, RulesWatcher independent review and original receipt lookup, unified scope isolation, and sign-out. |
| Static and environment checks | Ruff lint and format, strict mypy across 162 product files, dependency consistency and Git whitespace checks passed. |

The regression selection covers management API, configuration, credential,
dashboard, contract, management UI, RulesWatcher and inert Launcher behavior.
`evidence/final-regressions.txt` in the review ZIP records the reproducible
command. Browser runs use `tests/integration/management_ui/capture_browser.py`
with `--frontend`, `--modules`, `--delegates`, `--unified` or the default
onboarding mode.

Visual inspection used 1440 × 1000 desktop and 390 × 844 mobile captures for
both themes, plus execution unavailable, Notifications, configuration and
Launcher captures. The browser assertions checked containment at both sizes
and verified scopes and the superseded state on the running HTTPS fixture.

## Review gate

The review ZIP carries the committed diff, screenshots, qualification logs
and a SHA-256 manifest. The patch can be replayed over `c2cfc75` for review.
The candidate is ready for independent Windows synthetic offline review.

Installed-wheel and Linux qualification were outside this frontend run.
History, delivery health, other unavailable telemetry and operational
actions require their owning projections and separate authority. Native
credentials, runtime integration, protective shutdown, production hosting,
storage durability and all other DM-8 operational gates remain open. The
qualification used synthetic fixtures and loopback HTTPS. No real credentials,
broker connectivity, HistData access, heavy benchmarks, push or merge occurred.
