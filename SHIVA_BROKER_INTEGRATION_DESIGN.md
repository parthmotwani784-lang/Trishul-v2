# SHIVA Broker Integration Design

**Repository:** TRISHUL V2 — https://github.com/parthmotwani784-lang/Trishul-v2
**Audit baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`
**Branch:** `feature/shiva-broker-integration` (worktree `TRISHUL-V2-shiva-integration`)
**Design mode:** architecture audit and design gate only — **no live execution implementation**, no broker connection, no demo/live orders, no modification of existing SHIVA/Risk Authority/Guardian/MAM/A24/Phase 7.7/MT5 adapter source, no `.python-version`/`pyproject.toml`/`uv.lock` changes.
**Date:** 2026-12-25
**Supersedes:** none (first design). Depends on: `SHIVA_EXISTING_CAPABILITY_AUDIT.md`, `SHIVA_REUSE_MATRIX.md`.

---

## 0. Intent and constraints

Extend the existing SHIVA execution engine to support **eventual broker-backed execution through the existing MT5 adapter family**, without rebuilding SHIVA, duplicating execution engines, or introducing unnecessary infrastructure.

**Scope restrictions (from mandate):**
- Do not modify SHIVA source code yet (this is the design gate).
- Do not modify Risk Authority, Guardian, MAM, A24, or Phase 7.7.
- Do not modify MT5 adapters.
- Do not connect to MT5 or any broker; do not submit demo or live orders.
- Do not modify active databases or historical archives; no heavy benchmarks.
- Do not modify frozen V11; do not push/merge/modify main.
- Preserve the official CPython 3.14.11 baseline.

**Out of scope for this design (deferred to later, separately-gated phases):**
- Live/demo broker dispatch itself.
- Stop-order contract extension (requires versioned ADR).
- Production authenticated broker evidence custody and fencing.
- Phase 7.7 admission latency targets (p95 ≤50 ms / p99 ≤150 ms) — measured separately, not conflated.

---

## 1. Current architecture diagram (baseline)

```
APPROVED SIGNAL
    |
    v
[Decision Engine] --> [Risk Authority: reservation] --> [Account Guardian]
    |                                                   |
    +---------------------------------------------------+
                                                        v
                                  +---------------------------+
                                  | SHIVA (Shiva class)       |
                                  | src/trishul/shiva/execution.py |
                                  | - durable claim per       |
                                  |   (account, intent)       |
                                  | - Guardian-fenced submit  |
                                  | - SimulatedBroker ONLY    |
                                  +---------------------------+
                                                        |
                                                        v
                                  +---------------------------+
                                  | SimulatedBroker (fixture) |
                                  | accepted / partial_fill / |
                                  | filled / canceled /       |
                                  | rejected / unknown        |
                                  +---------------------------+
                                                        |
                                                        v
                                  +---------------------------+
                                  | ExecutionReport (contract)|
                                  | apply_report -> ledger    |
                                  +---------------------------+
                                                        |
                                                        v
                                  +---------------------------+
                                  | Risk Authority ledger     |
                                  | Guardian ledger (kill)    |
                                  +---------------------------+
```

**Binding constraint today:** `Shiva.__init__` requires `type(adapter) is SimulatedBroker`, and `submit` denies `account.environment != "offline"`. The MT5 `ExecutionAdapter` exists on a separate branch and is explicitly **not** connected to SHIVA's active path.

---

## 2. Proposed architecture diagram (target state)

```
APPROVED SIGNAL (TradeSignal)
    |
    v
[Decision Engine] --> [Risk Authority: reservation] --> [Account Guardian]
    |                                                   |
    +---------------------------------------------------+
                                                        v
                                  +-----------------------------------+
                                  | SHIVA execution coordinator       |
                                  | src/trishul/shiva/execution.py    |
                                  | - durable claim per (account,intent)|
                                  | - Guardian-fenced submit (reuse)  |
                                  | - routes to BrokerPort (port)     |
                                  | - unknown ACK => hold+reconcile   |
                                  +-----------------------------------+
                                                        |
                          +---------------------------+---------------------------+
                          |                                                       |
                          v                                                       v
            +----------------------------+                           +--------------------------+
            | BrokerPort (NEW port)      |                           | SimulatedBroker (offline)|
            | submit/modify/cancel/close |                           | (retained for offline    |
            | reconcile / lookup         |                           |  tests; unchanged)       |
            +----------------------------+                           +--------------------------+
                          |
                          v (adapter implements; NOT modified)
            +----------------------------+
            | MT5 ExecutionAdapter       |
            | src/trishul/adapters/mt5/  |
            | execution.py (demo-only)   |
            | strict identity verify;    |
            | never blindly retry;       |
            | unknown -> hold            |
            +----------------------------+
                          |
                          v (broker, not in scope)
            +----------------------------+
            | MT5 terminal / demo venue  |
            | order_send; retcodes       |
            +----------------------------+

Observability (read-only, reuse):
  NotificationEvent (source_module="shiva") --> Notification System --> Dashboard
  AccountView / ModuleView                  read-only execution observability
```

**Key design principle:** SHIVA owns the durable execution lifecycle (claim, reconcile, unknown-ACK hold). The broker adapter owns only translation and truthful reporting. SHIVA never overrides Risk Authority, Guardian, reservations, or account rules. Authorization is consumed, not re-issued, by SHIVA.

---

## 3. Existing versus missing capabilities

| Capability | Status | Source / notes |
|---|---|---|
| Durable claim per (account, intent) claimed→confirmed | EXISTS | `Shiva.submit`, `shiva_simulated_claims` |
| Guardian-fenced pre-dispatch authorization | EXISTS | `Shiva.submit` fenced-check sequence |
| Second Guardian fence before adapter effect | EXISTS | `Shiva.submit` post-commit re-check |
| Unknown ACK → hold, no blind retry | EXISTS | `Shiva.reconcile`, `ExecutionAdapter.reconcile` |
| Order lifecycle: market/limit/partial/fill/cancel/reject | EXISTS | `SimulatedBroker`, `ExecutionAdapter` (MT5 demo) |
| Strict account identity verification | EXISTS | `ExecutionAdapter.verify_identity`, `AccountAdapter.verify_identity` |
| Account-affine connector routing | EXISTS | `MT5Connector.route(account)` |
| Reservation + intent + outbox atomic commit | PROTOCOL ONLY | `ReservationStore`/`EventStore` (no impl) |
| Stop order type | MISSING | `OrderIntent.order_type` lacks "stop" (ADR needed) |
| Durable intent→broker_order_id ownership | EXISTS (reused) | `broker_order_ownership` + `broker_events` tables; no new claim columns |
| Production broker-authenticated dispatch authority | MISSING | `AdmissionProof.authorizes_dispatch == False` |
| Cross-restart durable adapter dedup | MISSING at adapter | delegated to SHIVA durable claim + existing ownership ledger |
| Slippage measurement | MISSING | timing spans exist; slippage not measured |
| Multi-account concurrent-session safety evidence | MISSING | single MT5 demo account qualified only |

---

## 4. Exact integration interfaces

### 4.1 New port: `BrokerPort`

A narrow port SHIVA depends on; the MT5 `ExecutionAdapter` (unchanged) is adapted to it by a thin, new SHIVA-side adapter shim (not the MT5 adapter itself).

```python
# New file: src/trishul/shiva/ports/broker.py  (proposed, not yet written)
from typing import Protocol, NamedTuple
from ..contracts.execution import OrderIntent, ExecutionReport
from ..contracts.identity import Identifier
from ..contracts.types import UtcTime, ExactDecimal, PositiveDecimal

class BrokerResult(NamedTuple):  # proposed
    status: str              # "accepted"|"partial_fill"|"filled"|"canceled"|"rejected"|"unknown"|"duplicate"
    reason: str
    report: ExecutionReport | None
    broker_order_id: Identifier | None
    broker_event_id: Identifier | None

class BrokerPort(Protocol):
    def submit(self, intent: OrderIntent, at: UtcTime) -> BrokerResult: ...
    def reconcile(self, intent: OrderIntent) -> BrokerResult: ...   # read-only, no resubmit
    def modify(self, intent: OrderIntent, broker_order_id: Identifier,
               price: ExactDecimal | None, stop: ExactDecimal | None,
               take: ExactDecimal | None) -> BrokerResult: ...
    def cancel(self, intent: OrderIntent, broker_order_id: Identifier) -> BrokerResult: ...
    def close_position(self, intent: OrderIntent, position_ticket: Identifier,
                       volume: PositiveDecimal | None = None) -> BrokerResult: ...
```

**Rationale:** SHIVA depends on a port (inversion), not on the MT5 adapter directly. The MT5 adapter is not modified; a SHIVA-side shim maps `BrokerPort` → `ExecutionAdapter` methods and `ExecutionResult` → `BrokerResult`. This preserves "do not modify MT5 adapters" and keeps SHIVA's `SimulatedBroker` restriction for offline tests.

### 4.2 SHIVA-facing contract reuse (unchanged)

- `OrderIntent` — idempotency key `(session.account, intent_id)`, purpose separation, `validate_for`-compatible reports.
- `ExecutionReport` — `broker_event_key = (session.account, broker_event_id)`, unknown cannot carry cumulative_quantity, `validate_for(intent)` fencing.
- `RiskReservation`, `ReservationCommit`, `EventEnvelope` — durable commit inputs.
- `GuardianState` — `mode=="healthy"`, `latch is None`, session/account match.
- `TerminalExposureReview`, `BrokerOrderReplacement` — terminal exposure reconciliation (existing on MT5 branch).

### 4.3 MT5 adapter interface reuse (unchanged, not modified)

- `ExecutionAdapter.submit/modify/cancel/close_position/reconcile/order_check` returning `ExecutionResult(status, reason, report, ...)`.
- `ExecutionAdapter.verify_identity()` before every operation.
- `MT5Connector.route(account)` — account-affine session.

### 4.4 Broker order ownership — reuse existing ledger (no new columns)

No new columns are added to `shiva_simulated_claims`. Broker order ownership is derived exclusively from the existing, authoritative ledger tables:

- **`broker_order_ownership`** (`src/trishul/risk_authority/ledger.py :: _broker_ownership_schema`) — binds `(account, ticket) → intent` with `replaces` chaining and `evidence` BLOB. Primary key `(account, ticket)`.
- **`broker_events`** (`src/trishul/risk_authority/ledger_schema.py`) — binds `(account, event) → intent` with digest and payload, keyed by `broker:{broker_event_id}`. Primary key `(account, event)`.

Together these provide the durable intent↔broker_order_id and intent↔broker_event_id mapping used for restart reconciliation. SHIVA must not add competing ownership columns to `shiva_simulated_claims` — that would create a forbidden second ownership ledger.

`broker_order_id`/`broker_event_id` are written only from an authenticated broker report (never inferred from an ACK alone). They anchor restart reconciliation.

### 4.5 Notification interface (read-only, reuse)

Execution lifecycle events emitted as `NotificationEvent(source_module="shiva", event_category=..., account_id=..., deduplication_key=...)`:
- `shiva.execution.submitted`, `shiva.execution.claimed`, `shiva.execution.unknown_ack`, `shiva.execution.reconciled`, `shiva.execution.protective_blocked`, `shiva.execution.kill_latched`.

Dashboard: `ModuleView(name="shiva", health=..., detail=..., provenance=...)`, `AccountView` per-account execution status/freshness. Read-only; cannot block hot path.

---

### 5.1 Execution lifecycle states (per intent)

The following states are distinct and must not be conflated:

| State | Meaning |
|-------|---------|
| **NEW** | Intent exists; reservation committed; Guardian clear. No claim yet. |
| **CLAIMED** | Durable claim row written (`shiva_simulated_claims`, state `claimed`). No broker dispatch attempted yet, or dispatch in flight / uncertain. |
| **DISPATCH_ATTEMPTED** | SHIVA called the broker port `submit`; outcome not yet known (ACK pending or lost). Claim stays CLAIMED; reservation held. |
| **UNKNOWN** | Dispatch outcome ambiguous (lost ACK / connection failure). Claim stays CLAIMED; **no resubmit**; reconcile required before further potentially-duplicative execution. |
| **VERIFIED_ACK** | Broker acknowledgement witnessed and validated (`report.validate_for(intent)` passed). Not yet claim confirmation — exposure/reservation still held until terminal state confirmed. |
| **PENDING** | Order accepted by venue but not yet filled (limit order resting). Reservation held. |
| **PARTIAL_FILL** | Broker-reported partial fill; cumulative quantity updated; reservation/liability adjusted transactionally. Not terminal. |
| **FULL_FILL** | Cumulative == requested; order complete. Reservation released; liability booked. |
| **CANCELED** | Order canceled (unfilled or partially filled then canceled). Reservation released. |
| **REJECTED** | **Authoritative rejection** — broker/venue refused the order. Distinct from ambiguous failure; terminal for this attempt. Reservation released. |
| **TERMINAL** | Order reached a final state (filled/canceled/rejected) verified via broker evidence; claim may be confirmed. |
| **CONFIRMED** | Claim row state set to `confirmed` after verified terminal evidence applied via `ledger.apply_report`. **Claim confirmation is not equivalent to order completion** — it is the durable record that the intent's execution evidence is reconciled. |
| **RECONCILED** | An uncertainty conflict has been reviewed and cleared via reconciliation; clearing the conflict does **not** itself release reservations, liabilities or market exposure — only verified terminal broker evidence does. |

```
NEW
 | (reservation committed + Guardian clear + intent durable)
 v
CLAIMED  <-- durable claim row written (state='claimed'); no dispatch yet
 | (SHIVA calls broker port submit)
 v
DISPATCH_ATTEMPTED  <-- broker submission in flight; ACK outcome unknown
 +----------------------+
 |                      |
 v                      v
VERIFIED_ACK        UNKNOWN (lost ACK / connection failure)
 | (report validate_for OK)|  (claim stays CLAIMED; reservation held;
 v   → PENDING/PARTIAL_/    |   no resubmit; reconcile before
 FULL_FILL/REJECTED        |   further potentially-duplicative exec)
PENDING                   RECONCILE (read-only broker lookup;
 |                          apply verified report; claim→CONFIRMED
 v   (order accepted, not   or stays CLAIMED if uncertain)
 PARTIAL_FILL             ...
 | (cumulative updated;     
 v   reservation/liability 
 PARTIAL_FILL             
 | (cumulative == requested) 
 v  
FULL_FILL  <-- terminal; reservation released; liability booked  
 | (claim → CONFIRMED only after verified terminal evidence applied)
 v
CONFIRMED  <-- durable record that execution evidence is reconciled
                     (NOT equivalent to order completion)
```

### 5.2 Rejection versus ambiguous failure

| Case | Evidence | Action | Reservation |
|------|----------|--------|-------------|
| **Authoritative rejection** | Broker returned a definitive `rejected` report that passes `validate_for(intent)` | Terminal for this attempt; claim stays held until reconcile confirms; reservation released on verified terminal evidence | Released on verified terminal report |
| **Ambiguous / unknown** | Lost ACK, connection failure, or report that cannot be witnessed/matched | `status="unknown"`; **no resubmit**; claim stays CLAIMED; reconcile required | Held until reconciliation resolves |
| **Proven no-dispatch** | Broker confirms no order exists under the correlated ticket/event key | Distinct from uncertain dispatch; may permit a fresh submission under a new operation identity | Released |

An absent broker record is **not** automatically proof that a submission never reached the venue. Multiple plausible matches on the same symbol must remain unresolved.

### 5.3 Claim confirmation versus exposure release

- **Claim confirmation** (`shiva_simulated_claims` state → `confirmed`) records that the intent's execution evidence is reconciled. It is **not** equivalent to order completion and does **not** by itself release reservations, liabilities, or market exposure.
- **Exposure release** happens only when verified terminal broker evidence (filled/canceled/rejected) is applied through `ledger.apply_report`, which updates `reservations.reserved/committed/filled/status` transactionally.
- Clearing an execution uncertainty conflict (`RECONCILED`) must **not** incorrectly release reservations, liabilities, or market exposure. Only verified terminal broker evidence does.

### 5.4 State transition table

| From | Trigger | Guard | To | Effect |
|------|---------|-------|----|--------|
| — | `reserve_policy` committed + Guardian clear | intent valid, within expiry, `purpose` consistent | CLAIMED | durable claim row inserted; exposure conflict recorded |
| CLAIMED | dispatch attempt (broker port `submit`) | Guardian second fence passes | DISPATCH_ATTEMPTED | reservation held; adapter invoked once |
| DISPATCH_ATTEMPTED | verified broker report (`accepted`/`filled`/`partial_fill`/`canceled`/`rejected`) | `report.validate_for(intent)`; witnessed via `broker_events` | VERIFIED_ACK → PENDING/PARTIAL_FILL/FULL_FILL/REJECTED | report applied transactionally; exposure/reservation adjusted |
| DISPATCH_ATTEMPTED | lost ACK / connection failure (`None`) | — | UNKNOWN | **no resubmit**; claim held; portfolio held; reconcile required |
| UNKNOWN | `reconcile()` read-only lookup returns matching report | report matches intent digest | CONFIRMED or stays CLAIMED | apply verified report; if no broker record → stays CLAIMED (uncertain) |
| CLAIMED | Guardian kill latched or state != healthy | second fence check fails | CLAIMED (held) | adapter not called; uncertainty preserved |
| PENDING/PARTIAL_FILL | lifecycle report (partial/fill/cancel) | `record(report)` for existing claim; valid transition | PARTIAL_FILL/FULL_FILL/CANCELED | `apply_report`; exposure updated transactionally |
| CLAIMED | `submit_many` duplicate (same account,intent) | claim already exists | CLAIMED | `reconcile_original_claim`; no re-execution |
| TERMINAL | verified terminal evidence applied | `ledger.apply_report` returns committed/replayed | CONFIRMED | claim state → `confirmed`; exposure conflict row deleted |

### 5.5 Recovery transitions (restart)

| Scenario | Before restart | After restart (new Shiva on same DB) | Action |
|----------|----------------|--------------------------------------|--------|
| Claimed, ACK lost, broker effect unknown | CLAIMED/UNKNOWN (held) | CLAIMED/UNKNOWN (held) | `reconcile()` read-only lookup; no resubmit until broker state known |
| Claimed, broker effect confirmed but claim not cleared | CLAIMED | CLAIMED | `reconcile()` applies witnessed verified report → CONFIRMED |
| Fixture process lost in-memory evidence | CLAIMED + `fixture_evidence_unavailable` | CLAIMED | reconcile via broker (venue) not fixture; claim held until broker evidence |
| Guardian killed post-claim | CLAIMED | CLAIMED | second fence blocks dispatch; uncertainty preserved until kill reconciled |

**Rule:** Unknown outcomes are reconciled **before** further potentially duplicative execution. No blind retry of ambiguous broker submissions. Do not claim exactly-once broker execution where the venue cannot guarantee it.

### 5.6 Order lifecycle actions covered

- Market order: `submit` → `ExecutionReport` (accepted/filled/rejected/unknown).
- Limit order: `submit` → pending (`accepted`); later partial/full fill.
- Modification: `modify` (price/stop/take, typed) → accepted/rejected/unknown.
- Cancellation: `cancel` → `canceled`.
- Partial fill: `partial_fill`; cumulative updated; reservation/liability adjusted transactionally.
- Full fill: `filled` iff cumulative == requested; reservation released; liability booked.
- Partial close: `close_position(volume=...)` → `filled`/`partial_fill`/`unknown` (broker echo > requested → unknown, reconcile).
- Full close: `close_position()` → `filled`.
- Rejection: `rejected` is authoritative and terminal (distinct from ambiguous `unknown`).

---

## 6. Safety invariants

These invariants must hold in every state and across every transition. They are derived from the master blueprint risk invariants and the existing SHIVA/MT5 semantics.

| # | Invariant | Enforced by |
|---|------|-------------|
| S1 | SHIVA executes only appropriately authorized actions; never overrides Risk Authority, Guardian, account rules, or reservation constraints. | Guardian-fenced submit; `AdmissionProof.authorizes_dispatch == False` |
| S2 | Account identity explicit in every intent, reservation, snapshot, broker event; no cross-account state leakage. | `OrderIntent.idempotency_key`, `ExecutionReport.broker_event_key`, `SessionIdentity` |
| S3 | No authorization reuse, stale authorization, or cross-account execution. | expiry fence (`created_at <= now < min(...)`), `verify_identity()` per operation, `validate_for(intent)` |
| S4 | Durable execution intent before broker submission; claim is the source of truth. | `shiva_simulated_claims` PK(account,intent) |
| S5 | Do not infer successful execution from an acknowledgement alone; preserve broker-reported quantities. | `ExecutionReport` unknown cannot carry cumulative_quantity; MT5 `close_position` unknown on echo mismatch |
| S6 | Unknown outcomes reconciled before further potentially duplicative execution; no blind retry of ambiguous submissions. | `reconcile()` read-only; submit on existing claim → `reconcile_original_claim` |
| S7 | No exactly-once claim where venue cannot guarantee it. | unknown status treated as uncertainty, not success |
| S8 | Guardian-authorized protective actions preserved; unresolved obligations honored; risk accounting intact. | separate Guardian path; `unresolved_portfolio`/`reconciliation_pending` block shared peers |
| S9 | No automatic liquidation or new financial policies. | design does not introduce flatten/retry; protective exits separate authority |
| S10 | Conflicting account/shared-budget writes serialized; stale workers fenced. | reservation store atomic commit; Guardian version check |
| S11 | Native terminal safety enforcement as defense in depth; account-affine connector ownership preserved. | `MT5Connector.route(account)` one session per account; `verify_identity()` |
| S12 | Unknown / conflicting execution evidence fails closed; shared portfolio blocked until scoped review. | `terminal_exposure_conflict`, `unresolved_portfolio_exposure` |
| S13 | Environment boundary: offline/demos only; no live broker path in this design. | `submit` denies `environment != "offline"`; MT5 adapter demo-only |

---

## 7. Dependency graph

```
                          (governance gates)
    Phase 7.7 qualification  MT5 multi-account qual  Owner dispatch approval
             |                         |                   |
             v                         v                   v
 [Admission latency targets]  [Concurrent-session evidence]  [Authenticated dispatch authority]
             |                         |                   |
             +-------------------------+-------------------+
                                         |
                                         v
                                  SHIVA broker dispatch (gated)
                                         ^
                                         |
    +------------------------------------+------------------------------------+
    |                      EXISTING (no modification)                        |
    v                       v                       v                       v
[Risk Authority]      [Account Guardian]     [MT5 ExecutionAdapter]   [MT5 Connector]
(reservation, sizing) (kill latch, state)   (submit/modify/cancel/   (account-affine
                                              close/reconcile)         session, identity)
    ^                       v                       v                       v
    |              [shiva_simulated_claims]  [ExecutionResult]      [MockTransport]
    |              (durable claim, extend)    (unchanged)            (offline tests)
    |                       |                       ^
    |                       v                       |
    +---------------- [Shiva] <---------------------+
              (durable claim coordinator;
               routes to BrokerPort; SimulatedBroker
               retained for offline tests)
    ^
    |
[OrderIntent, ExecutionReport, ReservationCommit, EventEnvelope, GuardianState]
   (contracts; unchanged)
    ^
    |
[NotificationEvent, AccountView, ModuleView]   (read-only observability; reuse)
```

**Layers (dependencies point toward contracts/domain):**
1. Contracts (execution, events, identity, decision, risk) — no dependency on SHIVA/adapters.
2. Persistence ports (`EventStore`/`ReservationStore`) — protocol only; SHIVA uses Guardian-ledger tables today.
3. Risk Authority / Guardian — authoritative; SHIVA consumes, never overrides.
4. SHIVA (`Shiva`) — durable claim coordinator; depends on contracts + Guardian ledger + `BrokerPort`.
5. `BrokerPort` (new, SHIVA-owned) — implemented by SHIVA-side shim over MT5 `ExecutionAdapter` (unchanged).
6. MT5 adapters (unchanged, demo-only) — broker translation; not imported by production SHIVA path until gated.
7. Notification / Dashboard — read-only observability, depend on execution events.

---

## 8. Execution performance (measurement, not targets)

Measure the proposed execution stages separately (per the mandate, do not conflate external broker latency with Phase 7.7 internal admission latency; do not invent latency targets without evidence):

| Stage | What is measured | Instrumentation |
|-------|------------------|-----------------|
| Internal dispatch | SHIVA claim + Guardian fence (pre and post) | `claim_ns` (existing `ExecutionOutcome`) |
| Adapter overhead | SHIVA-side shim → `ExecutionAdapter` call | new span (adapter_ns boundary) |
| Broker acknowledgement | MT5 `order_send` response time | adapter-level (not in this design scope) |
| Fill confirmation | partial/fill report application via `record()`/`apply_report` | `reconciliation_ns` (existing) |
| Reconciliation | `reconcile()` read-only lookup + apply | new span |
| Slippage | requested vs broker-filled price/quantity | **missing** — to be defined with broker evidence |

Existing `ExecutionOutcome(status, reason, claim_ns, adapter_ns, reconciliation_ns)` is retained and extended. No performance target is accepted until baseline reviewed (roadmap benchmark protocol).

---

## 9. Testing and observability

### 9.1 Test reuse (offline, deterministic)

| Test area | Reuse | New deterministic tests needed |
|-----------|-------|-------------------------------|
| Execution lifecycle (accepted/partial/fill/cancel/reject) | `SimulatedBroker`, `test_shiva.py` | broker-backed lifecycle via `BrokerPort` shim (offline mock) |
| Lost acknowledgement | `test_shiva.py :: test_lost_ack_*` | lost ACK across restart; reconcile without resubmit |
| Partial fills | `test_shiva.py :: test_simulated_partial_cancel_and_forged_receipt` | partial fill reservation adjustment |
| Restart recovery | `test_shiva.py :: test_restarted_broker_without_receipt_cannot_resubmit` | new Shiva on same DB; reconcile; no resubmit |
| Account isolation | `test_shiva.py` (multiple_accounts); MT5 connector isolation tests | multi-account claim isolation via `BrokerPort` |
| Stale authorization | `test_shiva.py :: test_expired_authorization_cannot_reach_simulator` | expiry fence through `BrokerPort` |
| Protective actions | Guardian protective path tests (`test_a24_*.py`) | protective intent rejected by SHIVA (purpose separation) |
| Unknown outcome | `test_execution.py :: test_lost_acknowledgement_unknown_no_retry` | unknown → reconcile → no blind retry |
| Forged receipt | `test_shiva.py :: test_simulated_partial_cancel_and_forged_receipt` | `validate_for(intent)` rejects mismatched report |

### 9.2 Deterministic test matrix (proposed)

| Test | Scenario | Expected |
|------|----------|----------|
| T1 | submit accepted report | claim→confirmed; exposure cleared; `adapter_ns` > 0 |
| T2 | lost ACK | status=unknown; claim held; `broker.calls == 1`; no resubmit |
| T3 | lost ACK then reconcile with broker report | claim→confirmed; no additional submission |
| T4 | restart (new Shiva, same DB) with unresolved claim | reconcile applies broker evidence; claim→confirmed or stays held |
| T5 | duplicate submit same (account,intent) | `reconcile_original_claim`; no re-execution |
| T6 | stale/expired intent | denied; adapter not called |
| T7 | Guardian kill latched | denied; `claim_guardian_changed`; adapter not called |
| T8 | forged report (wrong account/intent) | `simulated_evidence_mismatch` / `execution_scope_mismatch` |
| T9 | shared portfolio peer blocked on unresolved exposure | peer `reserve_policy` → `unresolved_portfolio_exposure` |
| T10 | partial fill then cancel | cumulative adjusted; reservation transactional |
| T11 | broker echo volume > requested on partial close | `unknown`; no fill quantities; reconcile required |

### 9.3 Observability (read-only, reuse)

- `NotificationEvent` with `source_module="shiva"` for lifecycle transitions (deduplication key account-scoped).
- `ModuleView(name="shiva", health=healthy|degraded|blocked|stale|unavailable)`.
- `AccountView` per-account execution status, freshness, provenance.
- All values null when unknown; never invent zeroes (dashboard model invariant).

---

## 10. What proceeds independently vs. what waits

**Can proceed independently (this design gate, offline, read-only):**
- This audit + reuse matrix + design + implementation plan.
- New `BrokerPort` port definition in SHIVA.
- SHIVA-side adapter shim (maps `BrokerPort` → MT5 `ExecutionAdapter`) — offline mock transport only.
- Extension of `shiva_simulated_claims` with `broker_order_id`/`broker_event_id` columns (schema only, no live data modification).
- Deterministic offline tests using `SimulatedBroker` and `MockTransport`.
- Read-only notification/dashboard event definitions.

**Must wait for Phase 7.7 and MT5 dependency gates:**
- Any actual MT5 broker connection or demo/live order submission (MT5 Stage C budget exhausted; separate approval).
- Multi-account concurrent-session safety evidence (MT5 multi-account qualification outstanding).
- Partial-close qualification (MT5 C6 deferred).
- Phase 7.7 integrated performance/capacity acceptance (Guardian/maintenance evidence failures unresolved).
- Production authenticated broker evidence custody, fencing, idempotency guarantees (PHASE_08_SHIVA_OFFLINE.md gate #3).
- Stop-order contract extension (owner-approved ADR).
- `ReservationStore`/`EventStore` storage implementations (Phase 5/A01 store approval).
- Slippage measurement baseline.

---

## 11. Offline, demo and production qualification boundaries

| Boundary | Allowed in this design | Gate required for next step |
|----------|----------------------|----------------------------|
| Offline (mock transport / SimulatedBroker) | ✅ design, port, shim, tests | none beyond this design approval |
| MT5 demo (Stage A/B read-only) | ✅ already completed (adapter branch) | adapter branch is frozen; do not modify |
| MT5 demo execution (Stage C) | ❌ not in scope | separate owner approval; Stage C budget exhausted (5/5) |
| Multi-account MT5 | ❌ not evidenced | MT5 multi-account terminal qualification |
| Live/production | ❌ not authorized | Phase 15/16 owner approval; PHASE_08 gates #1–#3 |

---

## 12. Safety statement

This design preserves all existing safety invariants: SHIVA consumes authorization (never issues it), Guardian and Risk Authority remain authoritative, unknown outcomes are holds not permissions, protective actions stay on the independent Guardian path, no automatic liquidation is introduced, and no broker connection or order is made in this design. Broker-backed dispatch is explicitly gated on Phase 7.7 qualification, MT5 adapter/multi-account qualification, and separate owner approval of authenticated dispatch authority.

---

*Related: SHIVA_EXISTING_CAPABILITY_AUDIT.md, SHIVA_REUSE_MATRIX.md, SHIVA_IMPLEMENTATION_PLAN.md. Stop here — await owner approval before implementation.*