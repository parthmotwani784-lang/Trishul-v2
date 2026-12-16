# A24 — Brahma data coordination and dedicated live strategy runtime

**Status:** owner-approved architectural direction for isolated V6 research; production integration and phase promotion pending.

**Decision owner:** project owner, V6 brief of 2026-12-16.

**Supersedes:** A10's allocation of independent prediction/regime authority to Brahma, the Brahma row in `MASTER_BLUEPRINT.md`, the Phase 11 Brahma wording in `ROADMAP.md`, and any Decision Engine policy that assumes a Brahma predictor. Accepted main files are not amended by this research branch.

## Decision

Vishnu continuously discovers, combines and researches executable strategy candidates outside the live path. Brahma coordinates live market data, freshness and account-rule information; it is not an independent predictor or execution authority. Market-regime features may be produced by the shared Feature Factory and consumed by approved executable strategies. A dedicated Live Strategy Runtime continuously evaluates independently approved immutable strategy versions using the same causal strategy and feature semantics as historical research. It emits typed signals, not orders. The Decision Engine resolves signals and conflicts; Multi-Account Manager determines account eligibility; Risk Authority and Guardian retain financial authorization and protection; Shiva alone executes durable authorized intents. Reconciliation feeds actual execution and position outcomes back to account-scoped strategy state. Research never blocks live evaluation.

## Consequences and affected contracts

- `contracts.market.MarketEvent` and Data Factory catalog need a sequenced, authenticated, availability-time-aware Brahma feed contract, completeness/freshness evidence and gap policy.
- `contracts.decision.Prediction` remains a historical accepted contract but is not a required live input under this direction. Its retirement or optional use needs a separate accepted contract migration.
- `contracts.decision.TradeSignal` needs strategy version/configuration, source event, feature state, expiry and typed protective proposals mapped from the research `Signal` without implying authorization.
- Strategy Registry needs immutable executable definition, reviewed approval provenance, deployment restrictions, revocation and version fence. Shadow and active states must be distinct.
- Decision Engine needs conflict resolution, account-independent signal reuse and account-specific downstream checks. Account management, Risk Authority, Guardian and durable ledger continue to own their accepted decisions.
- `contracts.execution.ExecutionReport`, ledger reconciliation and future Shiva feedback need authenticated account/venue/intent identity, cumulative fill, terminal evidence and contradiction quarantine. Strategy position state may update only from reconciled evidence.
- Open-position exit ownership and protective action must survive strategy version changes, research outage and feed interruption.
- `ARCHITECTURE_DECISIONS.md`, blueprint, roadmap, system requirements, deployment runbooks and relevant tests need a reviewed official amendment before production integration. The blueprint is intentionally untouched here.

## Alternatives and risks

Keeping Brahma as a predictor would preserve A10 but conflict with this owner direction and duplicate strategy signal authority. Letting Vishnu evaluate live would create a research dependency in the hot path. Treating a signal as a fill would corrupt account exposure. The chosen direction requires a new runtime and reconciled feedback contract; it does not relax Risk Authority, Guardian, durable intent or protective-exit gates.

## Acceptance evidence still required

Contract mapping and governance review; historical/live feature and signal parity; account-scoped feedback/restart reconciliation; bounded queue/gap and freshness tests; shadow-to-active fencing and open-position handoff; P7.7 integrated performance and financial safety gates; separate broker/deployment authorization. No production backend, broker connectivity, Phase 8 or phase promotion is approved by this ADR alone.
