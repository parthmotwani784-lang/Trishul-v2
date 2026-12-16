# Proposed official blueprint amendment and contract inventory

This document is a review proposal under owner-approved A24. It does **not** edit the accepted master blueprint or production contracts.

## Proposed wording for the blueprint system boundary

Replace the Brahma row's independent prediction/regime assignment with: “Brahma coordinates authenticated live market data, freshness and account-rule information. It has no strategy-generation, prediction or execution authority.” Add: “Shared Feature Factory provides causal, versioned research/live feature semantics, including optional market-regime features.” Add: “Live Strategy Runtime loads independently approved immutable executable strategy versions, evaluates subscribed market events continuously, and emits typed signals without financial or execution authority.” Add a reconciled execution-feedback boundary from ledger/Shiva to account-scoped strategy state. Research remains asynchronous and cannot block live evaluation. Decision Engine, Multi-Account Manager, Risk Authority, Guardian and Shiva keep their accepted authorities.

## Affected accepted documents and contracts

| Owner | Affected source | Required reviewed change |
| --- | --- | --- |
| Governance | `docs/MASTER_BLUEPRINT.md` Brahma row, `docs/ROADMAP.md` Phase 11, `docs/ARCHITECTURE_DECISIONS.md` A10, `docs/adr/A10-brahma-prediction-policy.md` | Official supersession reference and phase-order review; retain historical record. |
| Market/data | `src/trishul/contracts/market.py` `MarketEvent`, Data Factory interface | Sequenced authenticated completed-bar/tick availability, feed-gap and freshness evidence; catalog provenance. |
| Strategy/decision | `src/trishul/contracts/decision.py` `TradeSignal`, `Prediction`; `src/trishul/contracts/events.py` event union | Immutable strategy/configuration and source/feature IDs, expiry, signal action, version fence; make predictor optional only through a separate migration. |
| Account authorization | `src/trishul/account_management.py`, `src/trishul/risk_authority/authorization.py`, policy/Guardian ledgers | Account-specific eligibility, sizing, reservations, policy and protective priority remain authoritative. No signal-implies-fill shortcut. |
| Execution/reconciliation | `src/trishul/contracts/execution.py` `OrderIntent`, `ExecutionReport`; durable ledger/outbox | Authenticated account/venue/broker order identity, cumulative fills, terminal contradiction quarantine, reviewed recovery and strategy ownership mapping. |
| Registry/deployment | A06/A08 strategy and artifact decisions | Independently reviewed approval, revocation, shadow/active fencing, compatible feature warm-up, open-position exit handoff. |
| Operations | A05/A09 security and performance decisions, future Shiva/runbooks | Independent process budgets, bounded queues, durable event replay, stale feed behavior and measured latency; no broker activation by A24 alone. |

The accepted `Prediction` contract and A10 evidence remain in source until a separate reviewed migration defines consumers and backward compatibility. Risk Authority, Guardian and execution safeguards are unchanged by this proposal.
