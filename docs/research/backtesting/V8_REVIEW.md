# V8 independent research review

Starting point: V7 local commit `26249eced37934897579e4033bec8177ebf6ff52`; accepted-main comparison base `5f1c4567ec394e6b3dd7b0df878bf59f0f177303`. This is an isolated research prototype under A24, with no accepted Risk Authority, Guardian, Phase 7.7 or production contract changes.

## Delivered

| Area | Research implementation | Verification |
| --- | --- | --- |
| Source freshness | Both `available_at` and original `event_at` must be within configured ages; stale bars block the market scope until explicit recovery. | `test_source_freshness_blocks_republished_old_bar` |
| Intent feedback | A bounded history retains terminal intent identities across subsequent intents. Contradictory late reports quarantine and reserve conservative authorized/pending quantity. History saturation blocks new risk rather than evicting an identity. | Older-intent and V7 late-fill tests |
| Protection during quarantine | Protective reports can be observed and audited while an account is quarantined. Uncertain actual exposure and pending liabilities remain held until reviewed reconciliation. | `test_quarantine_accepts_protective_observation_without_releasing_liability` |
| Shared features | Registered streams are keyed by instrument, timeframe and full specification. Duplicate strategies share calculation and identical-bar updates are idempotent. Warm-up returns `None`; absent volume provenance fails closed. | 36 indicator cases, reuse and parity tests |
| Multi-timeframe replay | Explicit higher completed-bar streams are merged at availability time before each primary decision. Missing streams, future source bars and noncausal order are rejected. | Positive replay and missing-stream tests |
| Screening | Complete lifecycles, marked net/equity, maximum drawdown and open liability now support configurable exact risk thresholds. | Screening threshold and V7 lifecycle tests |
| VISHNU and validation | Lazy bounded feature combinations use the same `Component`/`Runtime` semantics. Walk-forward, complete-trade block bootstrap, parameter sensitivity and spread stress call the actual synthetic simulator. Holdout input is rejected. | Candidate, actual validation and parity tests |

## Workflow and ownership

```mermaid
flowchart LR
  D[Synthetic Data Factory completed bars] --> F[Shared Feature Factory]
  T[Synthetic ticks] --> A[Completed bar aggregator] --> F
  V[VISHNU bounded proposals] --> R[Approved synthetic runtime]
  F --> R --> S[Account signals]
  S --> P[Simulator and explicit lifecycle events]
  P --> R
  P --> C[Complete trade and liability analytics]
  C --> W[Walk-forward / bootstrap / sensitivity / spread stress]
  W --> Q[Independent review gate]
```

The same `Runtime` and feature streams evaluate replayed and offline live completed bars. `AccountSignal` includes a nondeterministic monotonic evaluation timestamp; parity compares action, feature digest and quantity. Only available completed higher bars are visible to a primary decision. Source freshness applies to both paths.

## Remaining blockers

This is not production financial authority. Account/intent state and terminal history are memory-only; audit callback, reviewer and feedback are unauthenticated; a process crash cannot reconstruct a broker truth. A history bound deliberately quarantines the account. Guardian authority, F1/F2 durable ledger integration, broker order ownership, venue sessions/holidays, calibrated volume provenance, asynchronous tick gaps, true slippage/latency and cross-currency portfolio valuation still require accepted interfaces and independent review. The validation report is descriptive and cannot promote a strategy; an application-level partition check is not operating-system holdout isolation. No real data, broker or sustained performance tests were used.

Next gate: independent review of local V8 commit and cumulative patch; no push, merge or phase promotion.
