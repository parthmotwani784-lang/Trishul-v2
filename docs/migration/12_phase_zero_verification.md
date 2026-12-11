# Phase 0.5 verification of D01–D16

Second static inspection on 2026-12-11. Each cited range was read from an immutable Git blob at the stated pin. **VERIFIED** refers to behavior visible in the reviewed source. **PARTIALLY VERIFIED** refers to verified code patterns whose full consequence depends on policy, deployment or other paths. Synthetic cases below are desk checks and regression specifications. They do not show execution of either reference implementation.

| Key | Repository and audited commit | Local revision during review | Files in pin |
|---|---|---|---:|
| T | Trishul `ffa5c16afaa405b4d8b0b82f664d92a33c4bacea` | Clean `master` at pin | 677 |
| R | ROLEX `afd70cbd031de741c72e7cb04969a99904ffc0ca` | Clean `master` at pin | 693 |

The classification remains 14 verified and two partially verified. The second pass adds evidence about ROLEX Stage 5 kill wiring, Stage 6 floating-loss basis and comparison, and a Trishul equity reset assignment. The original reports remain unchanged. [Original defect register](05_verified_defect_register.md)

## Method

Use `git cat-file --batch` and targeted `git show` for exact pinned lines, `git ls-tree` for provenance and license-file checks, and read-only Git status and content fingerprints to check the working trees. No reference source was imported, built or run. Missing terminal or environment evidence is explicit per finding.

Standalone Python arithmetic and data assertions passed for the synthetic examples in D01, D02, D03, D04, D07, D08, D09, D13 and D15. The D09 assertion checked two explicit offsets, without exercising a broker clock or the repository's timezone helpers. These assertions check the examples only.

## D01 — Tick size and tick value

**VERIFIED**

- **Pinned evidence.** T `ea/meta_ea/src/RiskManager.mqh:255–275,532–536`; T `bridges/metaea_bridge/server/bridge_server.py:400–409`; R `propfirm-bot-stage6-complete/engine/risk_engine.py:69–76,97–114`.
- **Observed behavior.** The EA divides by raw price distance times monetary tick value. The bridge uses a unit multiplier. Stage 6 converts price distance to ticks before applying tick value and then adds modeled costs. The EA can also prefer a caller volume without enforcing the calculated risk bound.
- **Root cause and consequence.** Unnormalized units and multiple sizing authorities can understate stop loss or submit excess volume.
- **Synthetic reproduction and expected behavior.** Synthetic risk budget 12, stop distance 0.50, tick size 0.01 and tick value 2 per lot. At zero fees, expected 100 per lot and 0.12 lots on a 0.01 grid. The EA raw calculation yields 12 lots and the bridge raw suggestion 24 before external limits.
- **Proposed regression test.** Parameterize long/short broker-loss fixtures, currency conversion, different tick and point sizes, invalid or stale metadata and caller volumes. Assert final modeled loss stays within the tighter budget.
- **Migration dependency.** C14; A01/A03; Phases 3 and 5.
- **Runtime evidence outstanding.** Offline broker-metadata and loss-calculator replay, then separately authorized adapter parity. No terminal valuation was observed.

## D02 — Minimum volume exceeds budget

**VERIFIED**

- **Pinned evidence.** T `ea/meta_ea/src/RiskManager.mqh:260–275,539–547`; T `dash/quant_dash/backtester/risk_manager.py:74–97,127–146`; T `bridges/metaea_bridge/server/bridge_server.py:400–407`; R `propfirm-bot-stage6-complete/engine/risk_engine.py:55–66,102–114,272–277`.
- **Observed behavior.** EA floors then raises to minimum. The bridge clamps to a fixed minimum. Python simulation raises to minimum and rounds to nearest, followed by a separate rules check. ROLEX Stage 6 returns zero below minimum and then denies.
- **Root cause and consequence.** Minimum is treated as a floor on size rather than an eligibility threshold. A later rule check can catch some cases while a looser cap can still leave desired risk exceeded.
- **Synthetic reproduction and expected behavior.** Risk budget 5 and 1,000 modeled loss per lot yield 0.005 raw lots. Minimum 0.01 implies loss 10. Correct result is a rejected intent even if an independent firm cap is above 10.
- **Proposed regression test.** Test raw size below, at and just above minimum, nondecimal grids, costs, invalid stops and maximum caps. Assert the final broker-valid lot never raises modeled risk above the budget.
- **Migration dependency.** C14; A03; Phase 5.
- **Runtime evidence outstanding.** Offline fixture and broker-grid parity remain necessary. Stage 6 is a scoped correction candidate.

## D03 — XAUUSD price increments

**VERIFIED**

- **Pinned evidence.** T `dash/quant_dash/backtester/vectorized_engine.py:244–263,280–289,1967–1971`; T `dash/quant_dash/backtester/prop_compliant_engine.py:287–292`; R `ENGINE6_CAUSAL_FINAL_AUDITED/engines/common.py:65–80` and `ENGINE6_CAUSAL_FINAL_AUDITED/engines/engine_6_ote_smc_causal.py:31–45`.
- **Observed behavior.** Trishul vectorized sizing uses 0.0001 for non-JPY distance and applies gold money per 0.01 under its own convention. Another helper returns 0.01 and the prop engine falls back to 0.0001. Causal ROLEX sizing reads tick metadata but multiplies slippage by a fixed price increment.
- **Root cause and consequence.** Display, broker point and monetary tick units mix across paths. Stops, fills, sizing and backtest comparison can disagree.
- **Synthetic reproduction and expected behavior.** Use a synthetic XAUUSD price move of 1.00, tick size 0.01, point 0.001 and tick value 1.00 per lot. Correct risk is 100 per lot for that move before costs, and display at 0.10 is 10 pips. Legacy vectorized units give 10,000 times 1.00.
- **Proposed regression test.** Hold economics constant while varying display precision. Then vary tick size, point and currency in fixture specs and compare correct sizing, gap/slippage cost, mark-to-market and instrument suffix handling.
- **Migration dependency.** C07/C14/C25; A03/A06; Phases 3, 5 and 9.
- **Runtime evidence outstanding.** Yes. The proposed display convention is a V2 choice and still needs broker metadata and cross-engine acceptance.

## D04 — Holdout overlap and same-bar availability

**VERIFIED**

- **Pinned evidence.** T `loops/research/gate_validator.py:241–261,292–306`; T `loops/research/auto_pipeline.py:38–41,206–225`; R `propfirm-bot-stage9-ote-backtest/engine/ote_strategy.py:59–94`; R `ENGINE6_CAUSAL_FINAL_AUDITED/engines/common.py:46–59` and `ENGINE6_CAUSAL_FINAL_AUDITED/engines/engine_6_ote_smc_causal.py:17–45`.
- **Observed behavior.** Gate 1's span contains Gate 2's 2023–2024 window. Auto pipeline shows separate defaults. Stage 9 uses a bar close to create a POI that the same high/low can touch. Causal Engine 6 explicitly delays eligibility.
- **Root cause and consequence.** Split dates lack a sealed authority in the first path. A close-defined signal uses information from earlier within the same bar for entry eligibility in the second. Historical performance can be optimistic or evaluators can disagree.
- **Synthetic reproduction and expected behavior.** Place synthetic observation `bar-holdout` on 2023-06-01 and inspect both original date filters. Then create a POI at a synthetic bar close after its intrabar low crossed the zone. Correct outcome uses the observation only for held-out evaluation, and no action based on that POI before its next eligible event.
- **Proposed regression test.** Instrument train/tune/evaluate reads by digest and assert disjoint intervals plus horizon-aware purge/embargo. Append future bars and verify prior signal prefix and confirmation timestamps stay constant.
- **Migration dependency.** C04/C06; A06/A08; Phases 9–12.
- **Runtime evidence outstanding.** Yes. Data lineage, access gates, fill availability and performance effects need isolated replay.

## D05 — Hypothesis substitution

**VERIFIED**

- **Pinned evidence.** T `loops/research/auto_pipeline.py:430–484`; T `loops/research/gate_validator.py:1450–1469,1518–1526`; T `dash/quant_dash/backtester/strategy_interface.py:495–525,600–650,949–980`.
- **Observed behavior.** Fast validation substitutes crossover for EMA+ADX and OTE/SMC, and mean reversion for Fibonacci. Gate validation matches names and can fall back to crossover. Substitution can instead fail when parameters do not fit.
- **Root cause and consequence.** Execution class selection is decoupled from the recorded hypothesis. A pass can attest a different strategy or become a parameter error.
- **Synthetic reproduction and expected behavior.** Use a synthetic OTE revision and an engine registry supporting crossover only. Correct result is explicit unsupported before any performance gate, with the OTE revision preserved in the result.
- **Proposed regression test.** Use spy factories for full strategy/revision/parameter tuples and assert digest parity with every adapter. Unknown family, unexpected parameter and mismatched executable hash must reject.
- **Migration dependency.** C01/C02/C06; A06/A08; Phases 9, 10 and 12.
- **Runtime evidence outstanding.** Yes. Golden event traces and strategy identity require per-engine acceptance.

## D06 — Wrong-account routing

**VERIFIED**

- **Pinned evidence.** T `ea/meta_ea/src/MetaEA.mq5:434–476,498–535,567–576,857–894`; T `bridges/metaea_bridge/mql5/MetaEABridgeClient.mqh:284–289`; T `bridges/metaea_bridge/server/bridge_server.py:290–311`; R `propfirm-bot-stage5-complete/main.py:64–88`.
- **Observed behavior.** EA can accept a routed account ID while reading current-terminal account values and sending through that terminal. Execution uses the chosen ID in the magic computation, without binding terminal identity at submission. ROLEX Stage 5 starts one terminal connector.
- **Root cause and consequence.** A logical routing label and terminal identity can diverge. Risk can be valued against a different account and trades can be attributed incorrectly.
- **Synthetic reproduction and expected behavior.** Use fake session A with synthetic equity 10,000 and a route to fake account B with 4,000. Correct behavior refuses dispatch to A, obtains B-owned state and submits only through an authorized B session and current lease, or denies.
- **Proposed regression test.** Test two fake adapters on the same symbol, wrong account on reconnect and lease races. Assert no outgoing call on mismatch and no bleed across risk snapshots.
- **Migration dependency.** C10/C12/C13/N06; A02/A05/A07; Phases 6 and 8.
- **Runtime evidence outstanding.** Yes. Mock isolation first, then separately authorized demo identity verification.

## D07 — Duplicate close events and reconciliation

**VERIFIED**

- **Pinned evidence.** T `ea/meta_ea/src/MetaEA.mq5:308–313,591–608,623–664`; T `ea/meta_ea/src/RiskManager.mqh:287–304`; T `bridges/metaea_bridge/server/bridge_server.py:191–213,321–357`; T `loops/audit/audit_agent.py:330–374`; R `propfirm-bot-stage5-complete/core/trade_journal.py:63–78` and `propfirm-bot-stage5-complete/main.py:152–157,188–211`.
- **Observed behavior.** Each trade notification scans a rolling history window, records eligible deals and uses current routing for attribution. Bridge trade reporting increments before persistence without a seen-deal check. The reader and writer also use different path layouts. The Stage 5 main loop only observes local journal rows in the reviewed path.
- **Root cause and consequence.** No atomic event uniqueness, durable watermark or authoritative event account binding. Retries, overlapping scans or writer errors can duplicate P&L or lose visibility.
- **Synthetic reproduction and expected behavior.** Deliver one synthetic deal `deal-a` for net -25 twice, within one history window and again after restart. Correct ledger shows one net -25 and a matching audit row. A distinct partial-close deal must count independently.
- **Proposed regression test.** Replay repeats, distinct partial closes, same textual deal ID on separate scoped accounts, reorganized history, failed persistence and restarted writer. Assert identical totals, unique rows and stable attribution.
- **Migration dependency.** C21/C22/N04; A01/A02; Phases 5 and 8.
- **Runtime evidence outstanding.** Yes. Broker deal shapes, reversal/partial semantics and crash recovery require fixtures.

## D08 — Daily drawdown reset boundary

**VERIFIED**

- **Pinned evidence.** T `ea/meta_ea/src/RiskManager.mqh:361–387,422–439`; T `bridges/metaea_bridge/server/bridge_server.py:104–118,274–284,321–327,374–377`; R `propfirm-bot-stage5-complete/core/rules_engine.py:62–93` and `propfirm-bot-stage9-ote-backtest/stage6b_mt5_readonly.py:17–29`.
- **Observed behavior.** EA resets on terminal date change and one path assigns current equity from the peak. Bridge uses a cumulative in-memory counter with no reset in the reviewed state flow. Stage 5 uses a fixed UTC reset and prior observation; Stage 9 queries naive host midnight and estimates the opening balance.
- **Root cause and consequence.** Firm day, authoritative event time and boundary snapshot are not one durable contract. Remaining headroom can be reset early, late, against the wrong baseline or never.
- **Synthetic reproduction and expected behavior.** Mock two accounts on one UTC server. A cuts over at 22:00 UTC and B at 00:00 UTC. At 22:01 only A starts a new day once, with a valid boundary snapshot. A replayed event stamped 21:59 belongs to A's previous firm day.
- **Proposed regression test.** Test just-before/at/after cutoff, out-of-order events, gap at cutoff, deposits, restart and account isolation. Missing baseline must deny new risk under the proposed policy.
- **Migration dependency.** C15/N04/N07; A01/A03/A04; Phases 4, 5 and 7.
- **Runtime evidence outstanding.** Yes. Authoritative cutoff, deal clocks and cash/fee handling require approved rule and event fixtures.

## D09 — Timezone and daylight saving

**PARTIALLY VERIFIED**

- **Pinned evidence.** R `propfirm-bot-stage5-complete/core/rules_engine.py:62–69`; R `propfirm-bot-stage9-ote-backtest/stage6b_mt5_readonly.py:17–29` and `engine/time_utils.py:6–28` in that stage; T `ea/meta_ea/src/RiskManager.mqh:361–387`.
- **Observed behavior.** A fixed UTC hour and a host-naive query window appear in reset paths. ROLEX time helpers enforce aware input for conversions, but the read-only reset caller still uses naive host time.
- **Root cause and consequence.** A constant offset cannot follow a DST-observing firm's wall-clock cutoff. Host or server zone choices can move deals to the wrong rule day. Impact depends on the actual rule.
- **Synthetic reproduction and expected behavior.** A synthetic 17:00 New York cutoff maps to 22:00 UTC in standard time and 21:00 UTC in daylight time. On a daylight-time day a deal at 21:30 UTC belongs to the new rule day under that fixture even when the host zone changes.
- **Proposed regression test.** Pin tzdata. Assert both annual transitions, local fold/gap policy for ambiguous and nonexistent times, fixed-zone versus DST behavior, and rejection of naive timestamps at the adapter boundary.
- **Migration dependency.** C15/C16/N07; A03; Phases 3 and 4.
- **Runtime evidence outstanding.** Yes. Static patterns verified. Actual broker timezone and firm mapping require approved evidence.

## D10 — Persistent account state

**VERIFIED**

- **Pinned evidence.** T `ea/meta_ea/src/MetaEA.mq5:203–229,1004–1009`; T `bridges/metaea_bridge/server/bridge_server.py:104–118,548–552`; R `propfirm-bot-stage5-complete/core/rules_engine.py:50–60`, `propfirm-bot-stage5-complete/core/trade_journal.py:30–48` and `propfirm-bot-stage9-ote-backtest/stage6b_mt5_readonly.py:25–29`.
- **Observed behavior.** EA save routine only logs. Bridge starts with a fresh in-memory state. ROLEX has a trade journal and reconstructs an approximate daily starting balance in the read-only tool, with no authoritative risk restore in the reviewed paths.
- **Root cause and consequence.** Trade persistence does not preserve firm day, peak, latch, outstanding risk or last applied broker event. Restart can reopen risk or reset loss headroom.
- **Synthetic reproduction and expected behavior.** Synthetic account starts day at 10,000, peaks at 10,400, has a kill latch and an unresolved 40-unit reservation. Restart after a broker transmit with unknown ACK. Correct restore preserves peak, latch and unsettled exposure and gates new risk pending reconciliation.
- **Proposed regression test.** Inject death before commit, after commit and before broker ACK reconciliation. Compare uninterrupted state with restored state and repeat recovery twice.
- **Migration dependency.** C14/C15/N04; A01/A04; Phases 5, 7 and 8.
- **Runtime evidence outstanding.** Yes. Crash and replay need transactional fault injection with a fake broker.

## D11 — Bridge trust boundary

**VERIFIED**

- **Pinned evidence.** T `bridges/metaea_bridge/server/config.yaml:4–8`; T `bridges/metaea_bridge/server/bridge_server.py:274–287,544–562`.
- **Observed behavior.** The service config defaults to all interfaces and uses insecure gRPC; registration takes account metadata and instance input without a demonstrated application identity/account authorization binding in the reviewed handler.
- **Root cause and consequence.** Transport, service identity and authorization are incomplete in source. Exposure depends on deployment, firewall and OS permissions.
- **Synthetic reproduction and expected behavior.** Use an inert configuration/authorization test fixture with no trusted adapter identity. Correct startup rejects an unauthenticated execution endpoint, and policy evaluation denies the request without changing state.
- **Proposed regression test.** Test production-like configuration validation and scoped identity policy in a mock boundary. Include missing credentials, revoked session, cross-account scope and reconnect. No network probes are needed for static evidence.
- **Migration dependency.** C12/N08; A02/A05; Phase 8 and release security review.
- **Runtime evidence outstanding.** Yes. Transport, OS permissions and deployment policies require authorized verification.

## D12 — Incomplete or fail-open kill handling

**VERIFIED**

- **Pinned evidence.** T `bridges/metaea_bridge/server/bridge_server.py:411–427`; T `bridges/metaea_bridge/mql5/MetaEABridgeClient.mqh:117–122,292–306`; T `ea/meta_ea/src/MetaEA.mq5:463–485`; R `propfirm-bot-stage5-complete/core/risk_manager.py:66–68`, `core/rules_engine.py:133–154` and `main.py:94–109` in that stage.
- **Observed behavior.** Bridge reports unknown account as not killed and evaluates realized daily loss in the rest of that handler. EA ignores the bridge risk call's success flag and its parser defaults missing `allowed` to true on the successful response branch. ROLEX Stage 5 extends a violation list using positions but gates emergency close on the prior boolean computed without positions.
- **Root cause and consequence.** Missing data and kill trigger inputs are inconsistent. Strategy denial, account latch, protective action and restart have no common durable authority. A floating-only violation can appear in the list without triggering the Stage 5 close branch.
- **Synthetic reproduction and expected behavior.** Use a fake response with no explicit risk decision, or a Stage 5 model with healthy daily/overall budgets and a floating-only breach. Correct implementation denies new risk in both cases, persists the relevant latch and uses only the separately authorized protective path.
- **Proposed regression test.** Inject timeout, missing boolean, unknown account, floating-only violation, close rejection, partial fill and restart. Assert no new-risk submission and operator-controlled latch reset after reconciliation.
- **Migration dependency.** C12/C14/C17/N06; A04/A05; Phases 7 and 8.
- **Runtime evidence outstanding.** Yes. MQL bridge compile/behavior, emergency action safety and disconnect/retry need mocks and later authorized proof.

## D13 — Floating drawdown coverage

**PARTIALLY VERIFIED**

- **Pinned evidence.** T `ea/meta_ea/src/RiskManager.mqh:153–177,324–331`; T `bridges/metaea_bridge/server/bridge_server.py:374–398,411–427`; R `propfirm-bot-stage5-complete/core/rules_engine.py:108–115,125–154`; R `propfirm-bot-stage6-complete/engine/risk_engine.py:205–212`; R `ENGINE6_CAUSAL_FINAL_AUDITED/engines/common.py:124–133`.
- **Observed behavior.** Trishul daily branches use realized P&L; equity still feeds max drawdown. ROLEX Stage 5 has explicit floating rules, while Stage 6 sums losing legs, uses a different comparison and checks before opening rather than continuously in that method. Causal Engine 6 updates max drawdown on realized exits.
- **Root cause and consequence.** Daily equity, net floating loss, gross losses and per-position limits are distinct bases. Policy and action timing differ across paths. Stage 5 wiring caveat is D12.
- **Synthetic reproduction and expected behavior.** Use synthetic equity down 600 from 10,000 with zero realized loss, daily limit 500 on equity, and overall headroom 1,000. Correct approved equity policy detects an open-only 600 breach. Use opposing position P&Ls to discriminate net and gross rules.
- **Proposed regression test.** Run boundary equality, net/gross/per-position, fees, hedging and stale-feed fixtures. Assert immediate deny or latch according to the active rule and preserve protective permission.
- **Migration dependency.** C14/C15/N04; A03/A04; Phases 4, 5 and 7.
- **Runtime evidence outstanding.** Yes. Per-firm policy selection, continuous marks and actionable enforcement remain unverified.

## D14 — Incompatible firm rule schemas

**VERIFIED**

- **Pinned evidence.** T `config/firms.yaml:1–25,426–429,529–532,1165–1167,1611–1613`; T `bridges/metaea_bridge/server/bridge_server.py:144–178`; R `propfirm-bot-stage5-complete/config/firms.yaml:10–22`, `propfirm-bot-stage6-complete/config/stage6_schema.yaml:5–27` and `propfirm-bot-stage9-ote-backtest/config/propfirm_selective.yaml:2–28`.
- **Observed behavior.** Consumers use distinct roots, field names, units and semantics. Trishul bridge can choose the first program, fall back to phase 1 and coerce missing limits to zero. Stage 6 documents null as disabled while Stage 9 adds reset and daily-loss modes.
- **Root cause and consequence.** Implicit normalization conflates missing, disabled and zero values, or selects a different program/phase. The active threshold may differ from the approved one.
- **Synthetic reproduction and expected behavior.** Use synthetic requests for unknown program `demo-b` and a profile with explicit disabled floating plus an omitted mandatory daily limit. Correct resolution denies unknown program and missing required rule while preserving explicit disablement where approved.
- **Proposed regression test.** Normalize versioned fixtures across schemas and assert percentages versus fractions, effective dates, aliases, explicit null handling and approved missing-data behavior.
- **Migration dependency.** C18/C19/N07; A03/A08; Phase 4.
- **Runtime evidence outstanding.** Yes. Policy owners must verify authoritative rules. Parser success cannot approve a rule.

## D15 — Non-atomic risk allocation

**VERIFIED**

- **Pinned evidence.** T `bridges/metaea_bridge/server/bridge_server.py:104–118,191–213,321–327,360–409,554–562`; T `ea/meta_ea/src/MetaEA.mq5:463–476`; R `propfirm-bot-stage5-complete/main.py:135–160,188–206` and `propfirm-bot-stage6-complete/engine/risk_engine.py:218–277`.
- **Observed behavior.** Snapshot-based checks are followed by separate submission. The bridge uses threaded handlers and shared mutable collections. Neither reviewed path reserves account and shared portfolio headroom together with a durable dispatch intent.
- **Root cause and consequence.** The same stale budget can authorize two callers. Partial writes, retries and ambiguous acknowledgement can double exposure or strand reservations.
- **Synthetic reproduction and expected behavior.** Barrier-release two synthetic intents of 70 against shared budget 100, even from different accounts. Each individually sees 100 in the legacy model. Correct transactional behavior commits at most one reservation with its intent and outbox, leaving no orphan after rollback.
- **Proposed regression test.** Test same-account and cross-account contention with deterministic barriers, transaction crash points, partial fills, cancellations, duplicate keys and unknown ACK. Assert conservation of account and portfolio headroom.
- **Migration dependency.** C14/N03/N04; A01/A09; Phases 5 and 8, P1/P2.
- **Runtime evidence outstanding.** Yes. Isolation, busy handling, correctness under contention and latency require an actual candidate ledger and fake adapters.

## D16 — Hardcoded deployment and account configuration

**VERIFIED**

- **Pinned evidence.** T `ea/meta_ea/config/account_mapping.json:2–4`, `config/system.yaml:5–8`, `bridges/mt5/config.yaml:4` and `scripts/backtest/run_nautilus_backtests.py:28–38`; R `propfirm-bot-stage9-ote-backtest/stage7_demo_execution.py:17–21,55–64`.
- **Observed behavior.** Tracked inputs contain account mapping or machine-specific paths. Research code has off-repository imports and the ROLEX demo harness embeds platform assumptions. Literal account and machine values are omitted here.
- **Root cause and consequence.** Source or host defaults can select the wrong environment, reduce portability or publish identifiers with otherwise reusable code.
- **Synthetic reproduction and expected behavior.** Start a synthetic offline setup from a clean checkout with no account mapping and unset terminal path. Correct behavior runs fake tests normally and rejects any adapter configuration that requires absent authorized identity or path.
- **Proposed regression test.** Test redacted config and local-only secret references, repository path independence and clean-host setup. Assert missing path and wrong environment fail safely. Scan reviewed tracked artifacts before any port.
- **Migration dependency.** C08/C10/C25/C26/N08; A05/A07; Phase 1 hygiene and later authorized adapters.
- **Runtime evidence outstanding.** Yes. Clean host portability and account/mode binding require environment tests. Source literals alone establish no credential validity.
