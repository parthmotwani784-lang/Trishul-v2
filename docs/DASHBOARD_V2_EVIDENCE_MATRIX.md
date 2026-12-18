# Dashboard V2 evidence matrix

This matrix records the audited accepted baseline at `eb60f493d304a03419e8dfd3364adc8162a50f59` before Dashboard V2 implementation. Read it with `DASHBOARD_V2_AUDIT.md`. Final delivered capabilities and actual checks must be recorded in `DASHBOARD_V2_IMPLEMENTATION.md` and `DASHBOARD_V2_TEST_REPORT.md`; the presence of a page or fixture is not runtime proof.

Classification vocabulary: **runtime evidence** means implemented with synthetic offline runtime-generated observations, never live or production evidence; **fixture evidence** means implemented with explicitly synthetic Dashboard fixture data; **awaiting evidence** means presentation exists without a connected source; **missing contract** means the baseline read projection cannot carry required evidence; **owner-deferred** means integration is outside this task.

| Page | Major capability | Audited classification | Owning evidence / missing contract |
| --- | --- | --- | --- |
| Overview | Current balance/equity/P&L and account counts | Fixture evidence | `dashboard/synthetic.py`, `models.AccountView`; totals require compatible complete scoped evidence. |
| Overview | Account Guardian state and committed liability exposure | Runtime evidence | `offline/observer.py._read`; only accounts with verified execution sessions are emitted. Balances/currency are not projected there. |
| Overview | Equity, balance, daily P&L and drawdown history | Missing contract | No financial series in baseline `DashboardSnapshot`; current-value bars are not history. |
| Overview | Module evidence summary | Fixture evidence / runtime evidence | Standalone `ModuleView`; unified A24 reconciliation and notification health only. |
| Overview | Recent notifications and completed trades | Missing contract | No notification row or completed-trade collection in baseline schema. |
| Accounts | Scoped current financial metrics and drawdown gauges | Fixture evidence | Pure `project_account` also accepts session-bound accepted account/checkpoint/exposure contracts. |
| Accounts | Account Guardian state, exposure and freshness | Runtime evidence | Unified observer; account display aliases are provisioned externally. |
| Accounts | Firm stage, rule mapping, trading days, allocations, financial histories | Missing contract | Not exported to baseline account view; missing does not imply core module absent. |
| Risk / Guardian | Current policy loss/allowance/breached flag | Fixture evidence | `DrawdownView`; no independent frontend risk decision authorized. |
| Risk / Guardian | Account Guardian mode and liability exposure | Runtime evidence | Read existing ledger observations through unified observer. |
| Risk / Guardian | Guardian/Risk process health and recovery timeline | Awaiting evidence / missing contract | Account Guardian mode is not a process heartbeat. Baseline audit contains only lifecycle outcomes. |
| SHIVA | Read-only execution summary ACK and account audit | Runtime evidence | `offline/observer.py.refresh`, scope correction in `DashboardService.view`. |
| SHIVA | Positions, pending/history orders, fills, ownership, recovery details | Missing contract | Underlying SHIVA/A24 evidence exists; baseline Dashboard summary does not carry its structured fields. |
| SHIVA | Measured latency distributions/slippage/fill rates | Awaiting evidence | Summary fields nullable; no production samples, compatible source population or percentile evidence. |
| BRAHMA | Responsibility description | Awaiting evidence | A24 documents data/freshness and rule coordination; baseline terminal's research-orchestration description is obsolete. |
| BRAHMA | Feed status, ticks, spreads, gaps, sessions, rule context | Missing contract | No market-feed monitoring projection exported to the baseline Dashboard. |
| VISHNU | Strategy revision, research status, review status, digest | Fixture evidence | `StrategyView` and `SyntheticSource`; awaiting review is distinct from approved research and execution permission. |
| VISHNU | Candidate funnel, robust/OOS/walk-forward metrics, parameter comparison | Missing contract | Frozen research artifacts exist but baseline strategy view does not carry these results or validation bindings. |
| Night Backtester | Queued/running/completed/failed job and report reference | Fixture evidence / runtime evidence | Standalone fixture jobs; unified `ResearchWorker.view` supervises actual bounded local synthetic research. |
| Night Backtester | Full morning report, top-ranked candidate analysis | Missing contract | Unified supervisor validates report identity/count and exports digest, not candidate results or ranking evidence. |
| Night Backtester | Worker connectivity/resource utilization/ETA | Awaiting evidence | Supervised job state is available in unified mode; no baseline worker/resource or reliable ETA projection. |
| Firm Rules | Rule revision, daily/overall limits, reset, source/Watcher state | Fixture evidence | `FirmRuleView`; `project_firm_rule` accepts verified caller source binding from accepted contracts. |
| Firm Rules | Connected unified rule/account mapping and restriction details | Missing contract | Unified observer does not export rules; no complete restriction inventory in Dashboard schema. |
| Data Factory | Coverage interval and completeness example | Fixture evidence | Synthetic XAUUSD M1 interval, not archive inventory. Completeness normalization must become explicit before percent formatting. |
| Data Factory | Verified instrument/month inventory and integrity/gap evidence | Awaiting evidence / missing contract | Data Factory manifests/checkpoints exist outside the baseline Dashboard source. Require provisioned bounded metadata, no archive scan. |
| System Health | Module evidence health | Fixture evidence / runtime evidence | Baseline fixture module labels and unified A24/notification source status. |
| System Health | CPU/RAM/disk, process uptime, queues, error/latency history | Awaiting evidence / missing contract | `PerformanceView` values null; no sampler or history source. Merged code is not runtime health. |
| Audit Logs | Scoped recent event timestamp/category/outcome/alias | Fixture evidence / runtime evidence | Unified observer returns last 100 verified lifecycle audit events. |
| Audit Logs | Search/sort/pagination, module/severity/details tracing | Missing contract / awaiting presentation | Baseline supports text filtering only; richer audit fields and retrieval contract absent. No unlimited history loading permitted. |
| Notifications | Durable delivery and recipient evidence | Missing contract | Existing durable notification service is accepted; Dashboard exports aggregate delivery health only. Recipient-safe read-only rows need a narrow adapter. |
| Notifications | Resend/acknowledge/dismiss/cancel controls | Owner-deferred | Mutations are prohibited by the Dashboard brief; no control surface should be added. |
| Trade Journal | Verified completed trades, fees, reasons, realized P&L analytics | Missing contract | Baseline audit outcomes do not constitute complete matched entries/exits. No inferred trade completion or profit factor permitted. |
| System Workflow | Approved architectural relationships and navigation | Awaiting presentation | `MASTER_BLUEPRINT.md`, A24 ADR, `a24/decision.py`, `a24/lifecycle.py`, `offline/observer.py`. Conceptual links must be labelled separately from runtime connections. |
| System Workflow | Research approval -> execution activation | Owner-deferred | No automatic promotion; independently approved immutable versions and downstream authority remain required. |
| Prop Firm Simulator | Future simulation presentation boundary | Owner-deferred | Independent workstream; page can reserve future results, rule revision, dataset/strategy bindings and pass/failure/payout views only. |

No row asserts validated historical coverage, real market connectivity, authenticated venue evidence or production health. A stale source remains stale after a successful render. Unknown values remain unknown, currencies/units must be explicit before aggregation, and server-side principal scope applies before any page or chart receives data.
