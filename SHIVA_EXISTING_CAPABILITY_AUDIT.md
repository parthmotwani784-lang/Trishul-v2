# SHIVA Existing Capability Audit

**Repository:** TRISHUL V2 — https://github.com/parthmotwani784-lang/Trishul-v2
**Audit baseline (stable main):** `eb60f493d304a03419e8dfd3364adc8162a50f59`
**SHIVA offline foundation branch:** `phase-08-shiva-offline` (commit `9cef4ff`, worktree `TRISHUL-phase08-shiva`)
**MT5 adapter family branch:** `feature/mt5-adapter-family` (commit `abb583442453950ca4e7a3c68bd10d8ed9ae00d9`, worktree `TRISHUL-V2-adapters`)
**Phase 7.7 Candidate A branch:** `research/p77-rolling-account-qualification` (commit `302be965ca4a800134209e8adbddcb27b845e3a7`, worktree `TRISHUL-p77-rolling-account-qualification`)
**Audit mode:** read-only — no source modified, no broker connected, no orders submitted.
**Audit date:** 2026-12-25

---

## 1. Purpose and scope

This audit establishes what execution capability already exists in TRISHUL V2, where it lives, what it guarantees, and where its boundaries are. It is the evidence base for the SHIVA broker integration design (`SHIVA_BROKER_INTEGRATION_DESIGN.md`) and reuse matrix (`SHIVA_REUSE_MATRIX.md`).

This audit is **read-only with respect to existing implementation**: SHIVA source, Risk Authority, Guardian, MAM, A24, Phase 7.7, MT5 adapters, and frozen V11 are studied but not modified. It does not implement live broker execution, connect to MT5, or submit demo/live orders.

## 2. Current architecture diagram

```
                         APPROVED SIGNAL (TradeSignal)
                                |
                                v
                    +---------------------+
                    |   Decision Engine   |  (eligibility, approved_quantity)
                    +---------------------+
                                |
                                v
                    +---------------------+
                    |   Risk Authority    |  per-order sizing, atomic
                    |   (Reservation)     |  account/portfolio reservation
                    +---------------------+
                                |
                                v
                    +---------------------+
                    |   Account Guardian  |  kill latch, equity/drawdown,
                    |   (GuardianState)   |  exposure, margin, health
                    +---------------------+
                                |
                                v
              +-----------------------------------------------+
              |   SHIVA execution coordinator                 |
              |   src/trishul/shiva/execution.py :: Shiva     |
              |   - durable claim per (account, intent)       |
              |   - Guardian re-fence before dispatch         |
              |   - SimulatedBroker fixture only (offline)    |
              |   - unknown ACK => hold, reconcile, no retry  |
              +-----------------------------------------------+
                                |
                                v
                    +---------------------+
                    |   SimulatedBroker   |  process-local fixture
                    |   (offline only)    |  accepted / partial_fill /
                    |                     |  filled / canceled / rejected
                    +---------------------+
                                |
                                v
                    +---------------------+
                    |   ExecutionReport   |  broker-verified quantities,
                    |   (contract)        |  unknown-ack handling
                    +---------------------+
                                |
                                v
                    +---------------------+
                    |   Risk Authority    |  apply_report, terminal
                    |   ledger            |  exposure conflict review
                    +---------------------+
                                |
                                v
                    +---------------------+
                    |   Guardian ledger   |  persistent kill latch,
                    |   state             |  unresolved obligations
                    +---------------------+
```

**Key boundary:** SHIVA today only talks to `SimulatedBroker` (process-local, offline). The MT5 `ExecutionAdapter` exists on a separate branch and is explicitly **not** connected to SHIVA's active path (see `MT5_ADAPTER_INTEGRATION_PLAN.md` on `feature/mt5-adapter-family`): "No connection to SHIVA's active execution path. SHIVA's SimulatedBroker restriction preserved."

## 3. SHIVA execution engine (offline foundation)

### 3.1 Source

| File | Contents |
|------|----------|
| `src/trishul/shiva/__init__.py` | "Offline-only SHIVA execution simulator; no live broker transport." |
| `src/trishul/shiva/execution.py` | `Shiva` class — durable claim coordinator |
| `src/trishul/shiva/simulator.py` | `SimulatedBroker` class — deterministic fixture broker |
| `src/trishul/shiva/protected_fixture.py` | (on `feature/mt5-adapter-family` only) durable offline venue evidence for entry with stop/take bracket |

### 3.2 Shiva class — behavior

`src/trishul/shiva/execution.py` — `Shiva(ledger: GuardianLedger, adapter: SimulatedBroker)`.

- **Constructor guard:** `type(adapter) is not SimulatedBroker` raises `ValueError("Only the built-in simulated broker is allowed")`. No MT5/real adapter can be injected today.
- **`submit(account, intent_id) -> ExecutionOutcome`:**
  - Denies immediately if `account.environment != "offline"`.
  - Runs the whole claim inside `self._ledger._write(claim)` (a single locked Guardian-ledger transaction).
  - Inside the transaction: verifies durable reservation status == "reserved"; decodes `OrderIntent`, `RiskRequest`, `AdmissionProof`, `EventEnvelope` outbox; checks Guardian state (`mode == "healthy"`, `latch is None`), enrollment, held exposure, checkpoint, exposure pair (registry/reconciliation), portfolio, shared-peer freshness, proof digest, expiry fence (`created_at <= now < min(intent, proof, guardian, lease, reservation, projection expiries)`).
  - On success inserts into `shiva_simulated_claims` table state `'claimed'` and a `conflicts` exposure row; performs a **second** Guardian/fence check after commit but before calling the adapter; raises `ValueError` if authorization expired before commit.
  - Calls `self._adapter.submit(intent, at)`; on `ValueError`/`OSError` or `None` report returns `("unknown", "reconcile_original_claim", ...)` — **no blind retry**.
  - `_record(intent, report)`: validates `report.validate_for(intent)`, looks up witnessed report via `adapter.lookup(intent)`, applies `ledger.apply_report(report)`; on committed/replayed (and status != "unknown") resolves the durable claim to `'confirmed'` and deletes the exposure conflict row.
- **`reconcile(account, intent_id) -> ExecutionOutcome`:** reads the durable claim payload, looks up `adapter.lookup(intent)` (no resubmission), `_record`s it. Returns `"absent"/"no_claim"` if no claim; `"unknown"/"fixture_evidence_unavailable"` if the fixture lost its evidence.
- **`record(report) -> ExecutionOutcome`:** applies a simulated lifecycle report only for an existing durable claim (`"denied"/"durable_claim_required"` if none).
- **`submit_many(requests)`:** batches up to 100 `(account, intent_id)` pairs, each submitted independently.
- **Timing:** `ExecutionOutcome(status, reason, claim_ns, adapter_ns, reconciliation_ns)` — monotonic durations for claim, fixture invocation, reconciliation. Instrumentation only, not latency acceptance evidence.

### 3.3 SimulatedBroker — behavior

`src/trishul/shiva/simulator.py` — `SimulatedBroker(*, lose_ack=False)`.

- Process-local fixture, in-memory `_events` keyed by `(hash(account), intent_id)`.
- `submit(intent, at)`: rejects non-offline / non-`new_risk` / out-of-window intents with `ValueError`; on first submission creates an `ExecutionReport(status="accepted", broker_order_id, broker_event_id, ...)`; returns `None` if `lose_ack` (lost acknowledgement), else the report. Duplicate intent with matching digest returns cached report (or `None` on `lose_ack`); conflicting digest raises `ValueError`.
- `lookup(intent)`: returns cached report only if digest matches; else `None`. Loss of fixture process = loss of evidence = uncertainty, not permission to resend.
- `transition(intent, status, at, *, cumulative, fill_price)`: advances `accepted`/`partial_fill` -> `partial_fill`/`filled`/`canceled`/`rejected`; enforces valid transitions (`cumulative` non-decreasing, canceled/rejected require `cumulative == previous`). Preserves broker-reported quantities.

### 3.4 Protected fixture (MT5 branch only)

`src/trishul/shiva/protected_fixture.py` — durable offline venue evidence for an entry with attached stop and take. Tables `shiva_brackets` and `shiva_bracket_events`; `binding()`, `attach()`, `append()`, `latest()`, `acceptance()`, `validate_event()`, `witness()`, `position_id()`. Brackets are bounded to 4096 events, sequence-ordered, and validated against `StrategyProtection` (stop/take bracket the reference price). Used by A24 lifecycle recovery (`a24/lifecycle.py`).

## 4. SimulatedBroker and protected execution fixtures

| Capability | File | Class / method | Guarantee | Limitation |
|---|---|---|---|---|
| Durable claim per account/intent | `shiva/execution.py` | `Shiva.submit` | one claim row, PK(account,intent), state claimed->confirmed | offline only; SimulatedBroker hard-coded |
| Unknown ACK hold | `shiva/execution.py` | `submit` / `reconcile` | `status="unknown"` => reconcile original claim, no resubmit | fixture evidence loss leaves claim held indefinitely |
| Portfolio block on unresolved exposure | `shiva/execution.py` + risk ledger | shared `unresolved_portfolio` / `reconciliation_pending` | peer account blocked until original reconciled | shared-portfolio coupling |
| Second Guardian fence pre-dispatch | `shiva/execution.py` | post-commit re-check | Guardian change => `"claim_guardian_changed"`, adapter not called | not atomic with a real venue (doc: PHASE_08_SHIVA_OFFLINE.md) |
| Fixture order lifecycle | `shiva/simulator.py` | `SimulatedBroker.submit`/`transition` | accepted/partial_fill/filled/canceled/rejected; valid transitions only | process-local, in-memory, not durable across restarts |
| Lost-ack simulation | `shiva/simulator.py` | `SimulatedBroker(lose_ack=True)` | returns `None` => unknown outcome | tests only |
| Protected bracket evidence | `shiva/protected_fixture.py` | `attach`/`append`/`validate_event`/`witness` | stop/take bracket, 4096 event cap, sequence order | MT5 branch only; offline evidence, not execution authorization |

## 5. A24 runtime and execution lifecycle

A24 (on `feature/mt5-adapter-family`) is the strategy/lifecycle layer that produces protected intents and consumes execution evidence. It is **not** part of SHIVA's active execution path today, but its contracts are relevant to durable execution identities.

| File | Class / method | Role |
|---|---|---|
| `src/trishul/a24/runtime.py` | `LiveRuntime` | bounded synchronous live owner; emits `TradeSignal`; `protection_evidence()` returns `StrategyProtection` (no execution authority) |
| `src/trishul/a24/lifecycle.py` | `Authorization`, `Receipt`, `history()` | reads ordered synthetic lifecycle from Guardian + venue evidence; raises `LifecyclePending` when reconciliation incomplete |
| `src/trishul/a24/protective_exit.py` | `Exit`, `ProtectiveReconciliationPending`, `read_exits()` | protective exit evidence |
| `src/trishul/a24/brahma.py` | `BarEvent` | market event representation |
| `src/trishul/contracts/strategy_protection.py` | `StrategyProtection` | exact source proposal bound to account-scoped immutable signal; offline evidence only |
| `src/trishul/shiva/protected_fixture.py` | `binding`/`acceptance`/`witness` | durable venue evidence binding intent<->protection |

`lifecycle.history()` requires: protection binding complete, signal acceptance recorded, claim state `'confirmed'`, venue report chain matches broker events, and exits reconciled — otherwise `LifecyclePending`. Unknown outcomes must be reconciled before further potentially duplicative execution.

## 6. Existing execution contracts and events

### 6.1 `src/trishul/contracts/execution.py` (Phase 2 baseline, unchanged on mt5 branch)

- `RiskReservation(kind, reservation_id, decision_id, session, portfolio_id, portfolio_revision, account_revision, currency, reserved_amount, created_at, expires_at)` — atomic reservation with expiry ordering.
- `OrderIntent(kind, intent_id, session, strategy, rule_digest, signal_id, instrument_id, side, quantity, order_type, limit_price, purpose, risk_decision_id, reservation_id, protective_authorization_id, created_at, expires_at)`:
  - `purpose == "new_risk"` requires `reservation_id`, `risk_decision_id`, no protective auth.
  - `purpose == "protective"` requires `protective_authorization_id` only, no reservation/decision.
  - `idempotency_key = (session.account, intent_id)` — account-scoped idempotency.
  - `order_type: Literal["market", "limit"]` — **no stop type** (documented contract extension needed for stop orders).
- `ExecutionReport(kind, report_id, intent_id, session, instrument_id, side, broker_order_id, broker_event_id, status, requested_quantity, fill_quantity, fill_price, cumulative_quantity, event_at, received_at)`:
  - `status: Literal["accepted","partial_fill","filled","canceled","rejected","unknown"]`.
  - Fill requires fill_quantity, fill_price, cumulative_quantity, broker_event_id, event_at; `unknown` cannot carry cumulative_quantity.
  - `validate_for(intent)` — fences report to originating intent/account.
  - `broker_event_key = (session.account, broker_event_id)`.

### 6.2 `src/trishul/contracts/events.py`

- `EventEnvelope(environment, producer_id, event_id, correlation_id, causation_id, event_at, received_at, processing_duration_ns, payload)` — versioned event envelope; `content_digest()` excludes receipt metadata; `compare_event(existing, incoming) -> "new"|"duplicate"|"conflict"`.
- `EventPayload` discriminated union includes `OrderIntent`, `ExecutionReport`, `RiskReservation`, `GuardianState`, etc.
- `ReservationCommit(decision, reservation, intent, outbox)` — validated inputs for all-or-none ledger write; enforces decision/intent/reservation/session/outbox coherence and lifetime ordering.

### 6.3 Extended execution contracts (MT5 branch `abb5834`, not in baseline)

- `TerminalExposureReview(session, intent_id, conflict_digests, evidence_digest, confirmed_at, final_quantity, no_live_remainder=True)` — reviewed assertion of final quantity and no live remainder (terminal exposure reconciliation).
- `BrokerOrderReplacement(previous_ticket, evidence_digest, predecessor_closed_unfilled=True)` — adapter evidence that an unfilled order was superseded without live remainder.
- `AdmissionProof(...)` — policy admission proof with `authorizes_dispatch: Literal[False]` (admission evidence, not dispatch authority).
- `ProtectiveRequest(session, enrollment_digest, registry_digest, reconciliation_digest, obligation, action, reduce_by, request_id)` — cancel/reduce with exact quantity semantics.

## 7. Reservation, liability and reconciliation mechanisms

### 7.1 Persistence ports (`src/trishul/ports/persistence.py`)

- `EventStore.read_event(key) -> EventEnvelope | None`; `EventStore.append_event(entry) -> "appended"|"duplicate"|"conflict"|"unknown"` — compare-and-append by identity; "Unknown outcomes require reconciliation before retry."
- `ReservationStore.commit_reservation(request) -> "committed"|"replayed"|"conflict"|"denied"|"unknown"` — one transaction checking budget revisions, constraints, freshness, fence; unknown result cannot authorize dispatch or blind retry.

No storage implementation exists yet in the baseline (protocol only, Phase 2). SHIVA's `execution.py` uses the Guardian ledger's private `_write`/table layout directly rather than these ports.

### 7.2 Risk Authority ledger (`src/trishul/risk_authority/ledger.py`)

- `apply_report(report)` — applies ExecutionReport; returns `"committed"|"replayed"|"conflict"|"denied"`; terminal exposure conflict (`"terminal_exposure_conflict"`) blocks shared peers until scoped review (`TerminalExposureReview` + proposer approval via `reconcile_terminal_exposure`).
- Broker order ownership: `broker_order_ownership` table binds native broker tickets per account; legacy duplicate bindings fail closed (`"ambiguous_legacy_broker_ownership"`); schema migration failure rolls back (`"unknown"`).
- Atomicity: `test_ownership_survives_writer_process_exit` shows a report applied in a subprocess persists and blocks conflicting claims on reopen.

### 7.3 Guardian ledger (`src/trishul/risk_authority/guardian.py`, `guardian_store.py`)

- `GuardianState(kind, guardian_state_id, account, session, rule_digest, observed_at, expires_at, state: Literal["clear","blocked","unknown"], kill_latched, reason)` — independent logical guardian per account; persistent kill latch.
- `unresolved_portfolio(db, portfolio_id)` / `reconciliation_pending(db, portfolio_id, at)` — shared-portfolio blocking predicates used by SHIVA's claim.
- Kill latch must be cleared and reconciled before reactivation (ADR A04).

## 8. Decision Engine

| File | Class | Role |
|---|---|---|
| `src/trishul/contracts/decision.py` | `TradeSignal`, `Prediction`, `RiskDecision`, `GuardianState` | typed decision inputs/outcomes, no policy |
| `src/trishul/contracts/risk.py` (mt5 branch) | `RiskRequest`, `SizingInputs`, `SyntheticApproval`, `BudgetConfig` | risk request inputs |
| `src/trishul/risk_authority/` | `authorization.py`, `eligibility.py`, `sizing.py`, `policy_checks.py` | authorization, eligibility, sizing, policy checks |

`RiskDecision.outcome == "approved"` requires fresh evidence (signal, snapshot, instrument all `"fresh"`), same fenced session, instrument valuation scoped to account, tick value currency == snapshot currency, expiry bounded by evidence. `OrderIntent` references `risk_decision_id` and `reservation_id`; `ReservationCommit` enforces intent quantity <= approved_quantity.

## 9. Account Guardian

| File | Class | Role |
|---|---|---|
| `src/trishul/contracts/decision.py` | `GuardianState` | clear/blocked/unknown, kill_latched, reason |
| `src/trishul/risk_authority/guardian.py` | `GuardianLedger` | continuous account-wide state |
| `src/trishul/risk_authority/guardian_store.py` | `stamp`, `unresolved_portfolio` | Guardian versioning, unresolved portfolio |

SHIVA's claim requires `GuardianState.mode == "healthy"`, `latch is None`, `current.session == intent.session`, `record_digest(current) == row["state"]`. Guardian change after claim => `"claim_guardian_changed"`, no adapter call.

## 10. Multi-Account Manager

| File | Class | Role |
|---|---|---|
| `src/trishul/account_management.py` | — | account registry |
| `src/trishul/risk_authority/eligibility.py` | — | enrollment, allocation, session lease/fencing |
| `src/trishul/contracts/identity.py` | `AccountIdentity`, `SessionIdentity` | account identity (environment, broker_id, server_id, account_id), session with fencing token |

Account-affine routing is a requirement (ADR A02): account identity explicit in every intent/snapshot/reservation/broker event; no cross-account state leakage. MT5 `MT5Connector.route(account)` reuses one session per account_id, never switches accounts during active operations.

## 11. Notification System

| File | Class | Role |
|---|---|---|
| `src/trishul/notification_system/contracts/notification.py` | `NotificationPayload`, `NotificationEnvelope`, `NotificationOutbox`, `NotificationEvent` | versioned notification event, deduplication key, outbox, delivery tracking |
| `src/trishul/notification_system/ports/` | intake, dispatch, monitoring, persistence, provider, reporting | notification ports |
| `src/trishul/notification_system/services/` | dispatch, intake, manager, monitoring, persistence, reporting | notification services |
| `src/trishul/notification_system/providers/` | control_plane, failure_injection, in_memory, local_durable | providers |

Relevant for SHIVA integration: execution lifecycle events (accepted/partial_fill/filled/canceled/rejected/unknown, reconcile start/complete, protective action) can be emitted as `NotificationEvent`s with `source_module="shiva"`, account-scoped `deduplication_key`, and `EventEnvelope` identity for idempotent delivery. Read-only dashboard observations use these events.

## 12. Dashboard Backend

| File | Class | Role |
|---|---|---|
| `src/trishul/dashboard/models.py` | `ModuleView`, `AccountView`, `DrawdownView`, `FirmRuleView`, `StrategyView` | read-model projections; `Provenance = "accepted_contract"\|"synthetic_fixture"\|"unavailable"`, `Health = healthy\|degraded\|blocked\|stale\|unavailable\|planned`; unknown values null, never invented zeroes |
| `src/trishul/dashboard/service.py`, `adapters.py`, `web.py`, `terminal.py` | dashboard service/adapters | read-only monitoring |

`AccountView` supports per-account balance/equity/exposure/drawdowns/guardian_mode/risk_state/freshness/provenance — suitable for read-only SHIVA execution observability (execution status per account/intent, unknown-ack holds, reconciliation state). `ModuleView.health` can surface SHIVA module health. Dashboard is read-only: "read-only monitoring cannot block hot path" (blueprint).

## 13. System Launcher

Inspected via `feature/system-launcher-readiness` branch and `docs/specifications/`. The System Launcher is responsible for process/service startup and environment promotion (ADR A05: authenticated scoped adapters, explicit promotion). Relevant to SHIVA integration only as the deployment/promotion boundary for any future adapter activation — not part of this audit's implementation scope.

## 14. Prop Firm Simulator

Inspected via `feature/prop-firm-simulator` branch (PR #26) and `docs/research/PROP_FIRM_MASTER_RULES.csv`, `docs/research/RULE_ENFORCEMENT_MATRIX.csv`. Relevant to SHIVA only insofar as firm-specific timezone/DST/reset semantics, daily/overall/trailing/floating loss, and exposure budgets are versioned rule inputs to Risk Authority/Guardian — not executed through SHIVA. Not modified in this audit.

## 15. Phase 7.7 Candidate A (frozen, commit `302be965`)

| Aspect | Status |
|---|---|
| Single-host SQLite, rolling occupancy triggers at ROLLING_VERSION 7 | studied read-only |
| Mandatory targets | single-account admission p95 ≤50 ms, p99 ≤150 ms, eligible signal admission ≥97%, zero mandatory safety violations |
| Known failures | Guardian and maintenance evidence failures unresolved; qualification incomplete |
| Relevance to SHIVA | SHIVA execution performance must be measured separately (dispatch, adapter, broker ACK, fill confirmation, reconciliation, slippage) and not conflated with Phase 7.7 internal admission latency |

## 16. MT5 Adapter Family (frozen, commit `abb5834`)

| Component | File | Class | Status |
|---|---|---|---|
| Shared connector | `adapters/mt5/connector.py` | `MT5Connector`, `SessionHandle`, `_AccountSession` | account-affine, one transport per account, health/reconnect |
| Transport | `adapters/mt5/transport.py` | `MT5Transport` protocol, `MockTransport`, `MT5PythonApiTransport` | mock for offline tests; official API only for demo qualification |
| Errors | `adapters/mt5/errors.py` | `MT5Error`, `MT5ErrorCode` | normalized error space |
| Mappings | `adapters/mt5/mappings.py` | `CanonicalInstrumentMap` | symbol/broker-suffix/canonical mapping |
| Market data | `adapters/mt5/market_data.py` | `MarketDataAdapter` | not connected to BRAHMA active runtime |
| Account | `adapters/mt5/account.py` | `AccountAdapter` | `AccountObservation`, `to_contract_snapshot`; demo-only, strict identity verify |
| Execution | `adapters/mt5/execution.py` | `ExecutionAdapter`, `MT5OrderRequest`, `ExecutionResult` | submit/modify/cancel/close/reconcile/order_check; demo-only; never blindly retries; lost-ack→unknown; in-memory dedup only (not durable across restart) |
| Qualification | `MT5_ADAPTER_QUALIFICATION.md` | Stage A/B/C complete | Stage C: 5/5 submissions, 0 positions/orders remaining; partial close deferred |

**Critical limitation documented:** MT5 `ExecutionAdapter` duplicate prevention is in-memory (`_in_flight` dict), **not durable across process restarts** ("Duplicate prevention is in-memory only (not durable across process restarts); documented limitation"). SHIVA's durable claim layer is what provides cross-restart idempotency.

## 17. Key limitations identified (audit findings)

1. **No live broker path in SHIVA.** `Shiva` constructor requires `SimulatedBroker`; `account.environment != "offline"` is denied. MT5 `ExecutionAdapter` is demo-only and explicitly not connected to SHIVA.
2. **No stop order type.** `OrderIntent.order_type` is `Literal["market","limit"]`; stop carried only adapter-internally (`MT5OrderRequest.stop_price`) pending contract extension via ADR.
3. **Adapter dedup not durable.** MT5 `ExecutionAdapter._in_flight` is lost on restart; cross-restart deduplication must be SHIVA's durable claim + broker reconciliation.
4. **No persistence implementation.** `ports/persistence.py` `EventStore`/`ReservationStore` are protocols only; SHIVA uses Guardian-ledger private tables directly.
5. **Phase 7.7 gates mandatory.** P7.7 integrated performance/capacity acceptance, legacy terminal-review migration, authenticated broker identity/evidence custody, non-atomic Guardian/dispatch races, unknown-ACK handling all remain mandatory production acceptance gates (PHASE_08_SHIVA_OFFLINE.md).
6. **Unknown ACK is not permission to retry.** Both SHIVA and MT5 adapter treat unknown outcomes as holds requiring reconciliation.
7. **Protective actions separate authority.** Guardian protective path is independent; SHIVA does not dispatch protective exits; automatic liquidation is not introduced.
8. **Multi-account not broker-qualified.** Single MT5 demo account only; multi-account isolation evidenced via mock transport only.

## 18. Audit conclusion

SHIVA today provides a durable, Guardian-fenced, offline execution coordinator with unknown-ACK holds and no blind retry, against a process-local simulated broker. The MT5 adapter family provides account-affine connect, submit/modify/cancel/close/reconcile with strict identity verification and truthful unknown-ACK reporting, but is demo-only, not connected to SHIVA, and lacks durable cross-restart dedup. The integration design must therefore: (a) extend SHIVA to route through the MT5 adapter behind the same Guardian-fenced durable-claim boundary, (b) add durable idempotency (claim + broker event key + reconciliation), (c) keep all execution authority (Risk Authority, Guardian, reservations) external to SHIVA, and (d) treat broker acknowledgement as ambiguous until reconciled. Work that can proceed independently (offline design, reuse matrix, contract audit) is separated from work gated on Phase 7.7 and MT5 adapter qualification (demo/live dispatch, performance targets, multi-account terminal qualification).

---

*End of audit. Related: SHIVA_REUSE_MATRIX.md, SHIVA_BROKER_INTEGRATION_DESIGN.md, SHIVA_IMPLEMENTATION_PLAN.md.*