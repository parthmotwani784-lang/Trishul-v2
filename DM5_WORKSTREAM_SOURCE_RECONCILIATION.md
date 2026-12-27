# DM-5 source reconciliation

Read-only comparison used locally available committed worktree heads. These
checks identify sources and boundaries for the UI. They do not import or
activate any independent workstream or certify its runtime configuration.

| Workstream and inspected checkpoint | What changed or limits the DM-5 surface |
|---|---|
| MAM and Risk Authority, consolidated `39b5291`, Phase 7.7 performance `38dc01d`, rolling routing `f264127` | Reuse `AccountProfile` and `BudgetConfig` field validation at the baseline. Rolling stores, migration results, admission and broker-facing reservations are internal. The MAM version panel is explicitly DM-4 account configuration evidence. It is not a runtime profile or new-risk clearance. |
| Guardian, Phase 7.7 `38dc01d` and rolling routing `f264127` | Preview only shared policy scalar bounds. Readiness, hold/reset, protective clearance and risk dispatch need authority projections. Management makes no Guardian writes. |
| SHIVA integration `de61024` | `shiva/ports/broker.py` separates submit, modify, cancel and close from management. No broker adapter configuration or invocation. Existing account detail owns any eligible credential interactions. |
| RulesWatcher `7048651` and consolidated `39b5291` | `ruleswatcher/store.py` owns source registration and health. The preview uses only the shared budget fields. No source changes, scraping, publication, scheduler edits or tokens are provisioned. |
| Data Factory `224f5ce`, HistData report worktree `bb1a2bb` | The `DatasetStore` manifest is the owner for lineage and coverage. No staging catalog, raw paths or historical data are read from the active filesystem. The screen explicitly reports missing projection. |
| Night Backtester `29bbe03` | The newer scheduling port defines windows and resource admission. Existing `ResearchJob` scalar limits are previewable, while scheduling, providers and checkpoints remain gated. |
| Notifications delivery `96e276a` | `WorkerBinding` and `WorkerResult` add attempt ownership and quiescence evidence. Claims and provider details remain internal. Preview uses the baseline priority and paired quiet-hour contract; no recipients or test sends. |
| BRAHMA `a052423` | `brahma/config.py` has freshness policies, subscriptions, resource limits, gap and overflow choices, as well as a credential reference and connection target. No operational projection is approved. Neither sensitive field becomes a form or a raw read. |
| VISHNU `cfe0303` | The workstream has distinct qualification and approval gates. Strategy identity and evidence are projection candidates only. No strategy generation, approval, activation or cross-dispatch is in DM-5. |
| Prop Firm Simulator `d56954a` | Simulator contracts and lifecycle are in the separate workstream. The screen identifies missing scenario/checkpoint projections. No lifecycle command, simulation kickoff or recovery of advanced checkpoints. |

Branches were inspected at their local heads, with no fetch, merge or
edits in the independent worktrees. Guidance in workstream reports was
used as evidence only. Newer source symbols that do not exist on the
DM-5 branch are not mirrored or redefined by the module screens.
