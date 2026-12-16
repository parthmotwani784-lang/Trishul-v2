# V7 focused remediation review

Local research continuation from V6 `35ddc8f5895c0883be33b2f500c92611df80f45e`, based ultimately on accepted main `5f1c4567ec394e6b3dd7b0df878bf59f0f177303`. A24 and the independent research/live boundary remain intact. Only synthetic research code, tests and research documents changed.

## Reviewed defects and corrections

| V6 finding | V7 correction | Focused evidence |
| --- | --- | --- |
| Protective close cleared a live pending order | Protective stop/take/external closure updates actual position, retains outstanding intent and pending quantity, and quarantines until terminal evidence and review. | `test_protective_close_preserves_pending_and_quarantine_allows_terminal_feedback` |
| Quarantine blocked protection | Quarantine blocks new-risk acceptance/submission but accepts matching fill, terminal cancellation/expiry and protective feedback. | Multi-account and protective-after-interruption tests |
| One expiration path released submitted orders | `signal_expired` applies only to an unaccepted, unauthorised signal. Accepted or authorized work is quarantined. `order_expired` requires matching submitted intent and cumulative terminal evidence; signal expiry alone cannot release order liability. | `test_signal_expiry_does_not_expire_submitted_order_or_release_liability` |
| Proposal quantity was treated as authorization | `order_authorized` requires explicit account-specific Fraction quantity and order expiry, bounded by the proposal. Partial/complete fills and pending liability use that amount. | `test_account_specific_authorized_quantity_and_duplicate_submission`; explicit two-account bridge fixture |
| Queue overflow did not block the market scope | Overflow marks the subscribed scope blocked; direct or queued evaluation cannot produce new risk until explicit recovery resets feature warm-up and records discarded queued events through the audit interface. | `test_queue_overflow_blocks_scope_until_explicit_recovery_and_warmup` |
| Partial exit fragments counted as trades | `CloseRecord` groups fragments by original entry order. Screening uses complete lifecycle count, marked equity/net, maximum equity drawdown and remaining open liability. Partial lifecycle exits remain visible but are not separate complete trades. | `test_partial_exit_fragments_group_into_one_complete_trade_and_marked_equity` |
| Feedback inferred from position snapshots | The simulator emits ordered `LifecycleEvent` records for accepted/rejected orders, partial/complete fills, terminal cancellation/expiry and protective closures. The bridge consumes these events directly. Lifecycle emission participates in the V4 in-process mutation journal. | `test_simulator_emits_explicit_fill_and_protection_events_with_atomic_rollback` |
| Duplicate submission and late/contradictory terminal evidence | Duplicate submission quarantines without releasing pending quantity. A last-terminal tombstone detects contradictory terminal reports and late fills; it retains conservative ambiguous capacity until reviewed reconciliation. | `test_late_fill_and_contradictory_terminal_preserve_ambiguous_capacity` |

The component library adds functional completed-bar trend (`mean_rising`), momentum (`return_above`), volatility (`range_below`), UTC session filter and a higher-timeframe rolling mean. Higher-timeframe inputs must be completed, aligned, available before the decision and younger than their timeframe duration. Unsupported timeframe/category combinations fail construction. Existing AND/OR/NOT semantics, incremental features and historical/offline-live evaluator remain shared.

## Synthetic result and verification

The bounded XAUUSD workflow still generates distinct trades for two strategies. In the recorded fixture one candidate has 2 complete trades, 58 USD closed net, 47 USD marked net, 11 USD maximum marked-equity drawdown and 203/2 USD open modeled liability. The other has 2 complete trades, -62 USD closed net, -53 USD marked net, 72 USD drawdown and 263/2 USD open modeled liability. These values are from synthetic price paths and exact Fraction accounting; they are not strategy-performance or maximum-loss evidence. See [financial evidence](V7_FINANCIAL_EVIDENCE.md), [parity/components](V7_PARITY_AND_COMPONENTS.md), and [test results](V7_TEST_RESULTS.md).

Final focused serial verification: **49 research tests passed in 2.19 seconds** on the existing Python 3.14.11 environment; Ruff and `git diff --check` passed. No accepted application regression suite or sustained benchmark was run.

## Remaining blockers

The runtime and terminal tombstone are memory-only. There is no process-crash replay, authenticated broker feedback, durable evidence quarantine, order-ownership registry, independent reviewer authentication, or actual production protective action. The simulator lifecycle has bounded fixture scope but is not a production ledger. A contradictory terminal report retains conservative quantity but cannot establish the true broker position; an explicit reviewed reconciliation still depends on an unauthenticated synthetic Boolean and review ID. Multi-instrument hedged and nonlinear contracts, venue fees/latency, exact stop/take cause in all combinations, cross-currency synchronized portfolio valuation, secure holdout isolation and broad strategy libraries remain unsupported. No accepted Risk Authority, Guardian, Shiva or Phase 7.7 module was changed. No broker connectivity, deployment or official phase advancement occurred.
