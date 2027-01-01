# SHIVA Reuse Matrix

**Repository:** TRISHUL V2 — https://github.com/parthmotwani784-lang/Trishul-v2
**Audit baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`
**SHIVA branch:** `phase-08-shiva-offline` (`9cef4ff`)
**MT5 adapter branch:** `feature/mt5-adapter-family` (`abb583442453950ca4e7a3c68bd10d8ed9ae00d9`)
**Mode:** read-only source-grounded audit; no existing code modified.
**Date:** 2026-12-25

---

## How to read this matrix

Each row is one existing capability. Columns:

- **Existing capability** — what exists today.
- **Exact source** — file, class, method.
- **Existing tests** — where it is exercised.
- **Current limitations** — what constrains reuse.
- **Reuse unchanged** — can be adopted as-is.
- **Extend existing implementation** — must be modified for broker integration.
- **Genuinely missing capability** — nothing exists; must be added.
- **Dependency & qualification blockers** — what must be true before reuse is safe.

Functionality is **not** classified as missing merely because it has a different name; equivalent behavior is credited. The matrix focuses on durable execution identities, authorization consumption, protective execution, order lifecycle, unknown outcomes, and restart reconciliation.

---

## 1. Durable execution identities

| # | Existing capability | Exact source (file :: class/method) | Existing tests | Current limitations | Reuse unchanged | Extend existing | Genuinely missing | Dependency & qualification blockers |
|---|---|---|---|---|---|---|---|---|
| D1 | Durable claim per (account, intent) with claimed→confirmed lifecycle | `src/trishul/shiva/execution.py :: Shiva.submit`, `shiva_simulated_claims` table | `tests/unit/test_shiva.py` (multiple_accounts, lost_ack, restart, crash_after_claim, kill_after_claim) | offline only; `SimulatedBroker` hard-coded in constructor; claims keyed by intent_id only | ✅ claim row + state machine + PK(account,intent) | ⬅ route claim through MT5 adapter instead of fixture; keep claim/confirm lifecycle | — | SHIVA adapter restriction; Guardian ledger private-table coupling |
| D2 | Order intent identity + idempotency key | `src/trishul/contracts/execution.py :: OrderIntent.idempotency_key = (session.account, intent_id)` | `tests/contract/test_v1_contracts.py :: test_intent_idempotency_scope_contains_account_and_environment` | `order_type` lacks "stop"; intent is immutable frozen contract | ✅ idempotency key; fenced account; purpose separation (new_risk vs protective) | — | — | contract changes need owner-approved ADR |
| D3 | Execution report identity | `src/trishul/contracts/execution.py :: ExecutionReport.broker_event_key = (session.account, broker_event_id)` | `tests/contract/test_v1_contracts.py :: test_report_must_match_intent_and_account` | `unknown` status cannot carry cumulative_quantity (by design) | ✅ broker_event_key; `validate_for(intent)` fencing | — | — | none |
| D4 | Event envelope identity + dedup | `src/trishul/contracts/events.py :: EventEnvelope.identity`, `content_digest()`, `compare_event()` | `tests/contract/test_v1_contracts.py` (duplicate/conflict) | envelope environment must match payload scope | ✅ new/duplicate/conflict comparison | — | — | storage backend not yet implemented (protocol only) |
| D5 | Reservation + intent + outbox atomic commit | `src/trishul/contracts/events.py :: ReservationCommit` | `tests/contract/test_v1_contracts.py :: test_reservation_bundle_*` | requires approved new-risk intent; lifetime ordering enforced | ✅ coherence validation | — | — | `ReservationStore` implementation is protocol only (`src/trishul/ports/persistence.py`) |

**Existing broker identity bindings (no second ledger needed):**
- **`broker_order_ownership` table** (`src/trishul/risk_authority/ledger.py :: _broker_ownership_schema`) binds `(account, ticket) → intent` with `replaces` chaining and `evidence` BLOB. Authoritative single source of truth for broker order ownership.
- **`broker_events` table** (`src/trishul/risk_authority/ledger_schema.py`) binds `(account, event) → intent` with digest and payload, keyed by `broker:{broker_event_id}`.
- These two tables together provide the durable intent↔broker_order_id and intent↔broker_event_id mapping for restart reconciliation. SHIVA must not add competing ownership columns to `shiva_simulated_claims` — that would create a forbidden second ownership ledger.

**Genuinely missing durable identities:**
- **Durable adapter-side in-flight dedup.** MT5 `ExecutionAdapter._in_flight` is lost on restart. SHIVA's durable claim (PK account,intent) plus the existing `broker_order_ownership`/`broker_events` ledger is the cross-restart source of truth; no duplicate store at the adapter layer.

---

## 2. Authorization consumption

| # | Existing capability | Exact source | Existing tests | Current limitations | Reuse unchanged | Extend existing | Genuinely missing | Dependency & qualification blockers |
|---|---|---|---|---|---|---|---|---|
| A1 | Guardian-fenced pre-dispatch authorization | `src/trishul/shiva/execution.py :: Shiva.submit` (reservation status, Guardian state, enrollment, exposure, checkpoint, proof, expiry fence) | `tests/unit/test_shiva.py` (kill_before_submit, expired_authorization) | offline only; second fence check not atomic with real venue | ✅ full fenced-check sequence | ⬅ keep fenced checks; swap adapter call for MT5 submit | — | Phase 7.7 admission targets; Guardian version alignment |
| A2 | Second Guardian fence immediately before adapter effect | `src/trishul/shiva/execution.py :: Shiva.submit` post-commit re-check | `tests/unit/test_shiva.py :: test_kill_after_claim_refuses_effect_and_preserves_uncertainty` | not atomic with venue dispatch (documented limitation in PHASE_08_SHIVA_OFFLINE.md) | ✅ re-check + `claim_guardian_changed` hold | — | non-atomic Guardian/dispatch race needs reviewed production design | mandatory production acceptance gate (PHASE_08_SHIVA_OFFLINE.md #3) |
| A3 | Admission proof (authorization evidence, not dispatch authority) | `src/trishul/contracts/policy_integration.py :: AdmissionProof` (`authorizes_dispatch: Literal[False]`) | `tests/unit/` Phase 6.5E | `authorizes_dispatch` is `False` — proof is evidence only | ✅ proof fields (policy, checkpoint, registry, reconciliation, frame) | — | — | Phase 6.5E policy integration gate |
| A4 | Protective authorization separate from new risk | `src/trishul/contracts/execution.py :: OrderIntent.coherent_intent` (purpose=="protective" requires `protective_authorization_id` only) | `tests/contract/test_v1_contracts.py :: test_intent_keeps_protective_authority_separate` | protective path not dispatched through SHIVA today | ✅ purpose separation | — | — | none |
| A5 | Risk decision approval gates quantity | `src/trishul/contracts/execution.py :: ReservationCommit` (intent.quantity <= decision.approved_quantity) + `RiskDecision.coherent_decision` | `tests/contract/test_v1_contracts.py :: test_reservation_bundle_rejects_broken_links` | approval requires fresh evidence; expires bounded by evidence | ✅ approved_quantity cap | — | — | Decision Engine + Risk Authority gates |
| A6 | MT5 account identity verification before every order | `src/trishul/adapters/mt5/execution.py :: ExecutionAdapter.verify_identity()` | `tests/unit/adapters/mt5/test_execution.py :: test_submit_account_mismatch_rejected` | demo-only (`environment != "demo"` rejected) | ✅ broker/server/account match; ACCOUNT_INFO verification | — | — | MT5 demo qualification (Stage A/B) complete; live not authorized |

**Missing authorization:**
- **No production broker-authenticated dispatch authority.** `AdmissionProof.authorizes_dispatch == False`; no contract or component grants dispatch authority to SHIVA for a real venue. **Genuinely missing.** — *blocker: separate owner approval + ADR for authenticated broker dispatch authority.*

---

## 3. Protective execution

| # | Existing capability | Exact source | Existing tests | Current limitations | Reuse unchanged | Extend existing | Genuinely missing | Dependency & qualification blockers |
|---|---|---|---|---|---|---|---|---|
| P1 | Protective intent (separate authorization) | `src/trishul/contracts/execution.py :: OrderIntent` (purpose=="protective") | `tests/contract/test_v1_contracts.py` | not dispatched through SHIVA today | ✅ contract shape | — | protective dispatch routing | separate protective authority (ADR A04) |
| P2 | StrategyProtection evidence (stop/take bracket) | `src/trishul/contracts/strategy_protection.py :: StrategyProtection` | `tests/unit/` A24 | offline evidence only; `environment == "offline"` | ✅ bracket validation (stop < ref < take for buy) | — | — | A24 production contract migration pending |
| P3 | Protective exit evidence + reconciliation | `src/trishul/a24/protective_exit.py :: Exit`, `read_exits()`; `a24/lifecycle.py :: history()` | `tests/unit/test_a24_*.py` | `LifecyclePending` raised until reconciliation complete | ✅ exits read from ledger | — | — | A24 governance amendment pending |
| P4 | Guardian protective path / kill latch | `src/trishul/contracts/decision.py :: GuardianState`; `guardian.py :: GuardianLedger` | `tests/unit/test_guardian.py` | independent of SHIVA dispatch | ✅ clear/blocked/unknown, kill_latched | — | — | kill latch reconciled before reactivation |
| P5 | Terminal exposure review | `src/trishul/contracts/execution.py :: TerminalExposureReview`; `risk_authority/ledger.py :: reconcile_terminal_exposure` | `tests/unit/test_execution_safety.py` | requires proposer approval | ✅ final_quantity, no_live_remainder | — | — | scoped review before portfolio unblock |
| P6 | MT5 close_position (full/partial) | `src/trishul/adapters/mt5/execution.py :: ExecutionAdapter.close_position` | `tests/unit/adapters/mt5/test_execution.py` | broker echo > requested → `unknown` (not authoritative); partial fill → `partial_fill` | ✅ truthful reporting, no silent truncation | — | partial close qualification outstanding on MT5 | MT5 Stage C partial close (C6) deferred |

**Missing protective execution:**
- **No protective exit dispatch through SHIVA.** Protective actions remain on the independent Guardian path. **Intentionally not extended** in this design ("Do not introduce automatic liquidation or new financial policies").

---

## 4. Order lifecycle

| # | Existing capability | Exact source | Existing tests | Current limitations | Reuse unchanged | Extend existing | Genuinely missing | Dependency & qualification blockers |
|---|---|---|---|---|---|---|---|---|
| L1 | Market order | SHIVA `SimulatedBroker.submit` (status accepted); MT5 `ExecutionAdapter.submit` (TRADE_ACTION_DEAL) | `test_shiva.py`; `test_execution.py :: test_submit_market_order_accepted` | SHIVA offline only; MT5 demo-only | ✅ SHIVA market path | ⬅ route SHIVA claim → MT5 submit for market | — | MT5 adapter not connected to SHIVA |
| L2 | Limit order | `OrderIntent.limit_price`; MT5 `ExecutionAdapter.submit` (TRADE_ACTION_PENDING) | `test_execution.py :: test_submit_limit_order_accepted` | V2 contract has no stop; limit price required exactly for limit | ✅ limit contract + adapter mapping | — | — | none |
| L3 | Stop order | **none in V2 contract**; adapter-internal `MT5OrderRequest.stop_price` only | — | **Genuinely missing** contract stop type | — | — | ⬅ stop order type needs versioned ADR + contract extension | `MT5_ADAPTER_DESIGN.md` documents required contract extension; owner approval |
| L4 | Order modification | `ExecutionAdapter.modify()` (TRADE_ACTION_MODIFY: price/sl/tp) | `test_execution.py :: test_modify_order` | demo-only; no durable modification record in SHIVA | ✅ adapter modify | — | durable modification intent + claim | SHIVA claim lifecycle does not cover modify today |
| L5 | Order cancellation | `ExecutionAdapter.cancel()` (TRADE_ACTION_REMOVE) | `test_execution.py :: test_cancel_order` | demo-only; cancel report has no fill | ✅ adapter cancel | — | — | none |
| L6 | Partial fill | `SimulatedBroker.transition("partial_fill")`; `ExecutionReport` cumulative_quantity | `test_shiva.py :: test_simulated_partial_cancel_and_forged_receipt` | cumulative ≤ requested; fill requires event_at/price/quantities | ✅ report model | — | — | none |
| L7 | Full fill | `SimulatedBroker.transition("filled")`; `filled iff cumulative == requested` | `test_shiva.py` | — | ✅ | — | — | none |
| L8 | Full close | `ExecutionAdapter.close_position()` (volume defaults to full) | `test_execution.py :: test_close_position_full` | broker echo > requested → `unknown` | ✅ | — | — | MT5 full close qualified (C5) |
| L9 | Partial close | `ExecutionAdapter.close_position(volume=...)` | `test_execution.py :: test_close_position_partial` | partial close qualification outstanding (C6 deferred) | ⬅ partial-fill reporting | — | durable partial-close intent/reconciliation | MT5 Stage C budget exhausted; separate approval |
| L10 | Rejection | `ExecutionReport.status="rejected"`; broker retcode not in success set | `test_execution.py :: test_submit_broker_rejection` | — | ✅ | — | — | none |
| L11 | Unknown / lost acknowledgement | `ExecutionReport.status="unknown"`; SHIVA `reconcile()`; MT5 `reconcile()` (no resubmit) | `test_shiva.py :: test_lost_ack_*`; `test_execution.py :: test_lost_acknowledgement_unknown_no_retry` | unknown cannot carry cumulative_quantity | ✅ unknown representation | — | durable unknown-ACK registry across restart | SHIVA claim holds until reconciliation |

---

## 5. Unknown outcomes and restart reconciliation

| # | Existing capability | Exact source | Existing tests | Current limitations | Reuse unchanged | Extend existing | Genuinely missing | Dependency & qualification blockers |
|---|---|---|---|---|---|---|---|---|
| U1 | Lost ACK → unknown, no retry | SHIVA `submit` returns `("unknown","reconcile_original_claim")`; MT5 `submit` returns `status="unknown"` | `test_shiva.py :: test_lost_ack_holds_shared_portfolio_and_reconciles_without_resubmit`; `test_execution.py :: test_lost_acknowledgement_unknown_no_retry` | SHIVA requires fixture evidence present to reconcile | ✅ no-blind-retry semantics | — | — | none |
| U2 | Reconcile original claim (no resubmit) | `Shiva.reconcile()`; `ExecutionAdapter.reconcile()` (read-only positions/orders) | `test_shiva.py :: test_restarted_broker_without_receipt_cannot_resubmit` | MT5 `reconcile()` matches by symbol only, not intent id/comment reliably | ✅ SHIVA reconcile holds claim | ⬅ MT5 reconcile should match intent id via comment/magic | — | MT5 adapter not connected to SHIVA |
| U3 | Restart recovery of durable claim | `Shiva.reconcile()` after `Shiva` re-instantiated on same DB | `test_shiva.py :: test_restarted_broker_without_receipt_cannot_resubmit` | fixture process-local evidence lost → `fixture_evidence_unavailable`; claim held | ✅ claim persists in DB across Shiva restart | — | durable broker evidence (positions/orders/deals) persists in venue, not adapter | MT5 multi-account terminal qualification outstanding |
| U4 | Cross-restart dedup | SHIVA durable claim PK(account,intent) | `test_shiva.py` | MT5 `_in_flight` lost on restart | ✅ SHIVA claim dedup | — | durable adapter dedup | SHIVA must be source of truth across restart |
| U5 | Unknown outcome blocks further dispatch | `submit` on existing claim → `reconcile_original_claim` | `test_shiva.py` | — | ✅ | — | — | none |
| U6 | Portfolio block on unresolved exposure | `unresolved_portfolio` / `reconciliation_pending` predicates | `test_shiva.py` (shared portfolio) | shared-portfolio coupling | ✅ | — | — | reconciliation before new admissions |

---

## 6. Reservation, liability and reconciliation mechanisms

| # | Existing capability | Exact source | Existing tests | Current limitations | Reuse unchanged | Extend existing | Genuinely missing | Dependency & qualification blockers |
|---|---|---|---|---|---|---|---|---|
| R1 | Atomic reservation commit | `ReservationStore.commit_reservation` (protocol) | `tests/unit/test_risk_authority.py` | implementation is protocol only; SHIVA uses Guardian-ledger private tables | ✅ protocol shape | — | `ReservationStore` storage implementation | Phase 5 Risk Authority storage gate |
| R2 | Event append (compare-and-append) | `EventStore.append_event` (protocol) | `tests/contract/test_v1_contracts.py` | storage backend not implemented | ✅ protocol | — | `EventStore` storage implementation | A01 store approval |
| R3 | Ledger apply_report + terminal exposure conflict | `risk_authority/ledger.py :: apply_report`, `reconcile_terminal_exposure` | `test_execution_safety.py` | terminal review needs proposer approval | ✅ | — | — | Guardian + risk storage gates |
| R4 | Broker order ownership binding | `broker_order_ownership` table; legacy duplicates fail closed | `test_execution_safety.py :: test_legacy_duplicate_bindings_remain_quarantined` | separate from SHIVA claim table | ✅ per-account ticket binding | — | intent→broker_order_id in SHIVA claim | schema migration evidence (MIGRATION_POLICY.md) |

---

## 7. Multi-account execution

| # | Existing capability | Exact source | Existing tests | Current limitations | Reuse unchanged | Extend existing | Genuinely missing | Dependency & qualification blockers |
|---|---|---|---|---|---|---|---|---|
| M1 | Account-affine connector routing | `adapters/mt5/connector.py :: MT5Connector.route()` / `open_session()` | `tests/unit/adapters/mt5/test_connector.py` (isolation tests) | single transport per account; no concurrent-session safety evidence | ✅ account-affine; no cross-account switch | — | concurrent-sessions-in-one-process safety evidence | MT5 multi-account terminal qualification outstanding |
| M2 | Account identity explicit in intent/report | `OrderIntent.idempotency_key`; `ExecutionReport` session.account | `test_v1_contracts.py` | — | ✅ | — | — | none |
| M3 | Strict identity verification per operation | `ExecutionAdapter.verify_identity()`; `AccountAdapter.verify_identity()` | `test_execution.py :: test_submit_account_mismatch_rejected` | demo-only | ✅ | — | — | MT5 demo qualification |
| M4 | No cross-account state leakage | AGENTS.md risk invariants; SHIVA per-account claims | `test_shiva.py` (multiple_accounts) | — | ✅ | — | — | none |

---

## 8. Performance measurement hooks

| # | Existing capability | Exact source | Existing tests | Current limitations | Reuse unchanged | Extend existing | Genuinely missing | Dependency & qualification blockers |
|---|---|---|---|---|---|---|---|---|
| E1 | Per-outcome monotonic durations | `ExecutionOutcome(status, reason, claim_ns, adapter_ns, reconciliation_ns)` | `test_shiva.py` (asserts claim_ns>0, adapter_ns>0) | instrumentation only, not latency acceptance evidence | ✅ | ⬅ add broker-ACK and fill-confirmation spans | slippage measurement | do not conflate with Phase 7.7 admission latency |
| E2 | Batch submit (≤100) | `Shiva.submit_many()` | `test_shiva.py :: submit_many` | per-account independent | ✅ | — | — | none |

---

## 9. Testing and observability reuse

| # | Existing capability | Exact source | Existing tests | Reuse for SHIVA integration |
|---|---|---|---|---|
| T1 | SimulatedBroker fixture | `simulator.py` | `test_shiva.py` | reuse for offline lifecycle tests (accepted/partial/fill/cancel/reject/lost-ack) |
| T2 | MockTransport | `adapters/mt5/transport.py :: MockTransport` | `tests/unit/adapters/mt5/*.py` | reuse for deterministic MT5 adapter tests incl. failure injection |
| T3 | Execution safety tests | `test_execution_safety.py` | terminal conflict, ownership, replay, replacement | reuse for terminal/ownership regression |
| T4 | Notification outbox + dedup | `notification_system/contracts/notification.py` | `tests/unit/notification_system/` | reuse for execution event notifications |
| T5 | Dashboard read models | `dashboard/models.py :: AccountView`, `ModuleView` | `tests/unit/test_dashboard.py` | reuse for read-only execution observability |
| T6 | MT5 adapter unit suite | `tests/unit/adapters/mt5/` | 79 passed offline | reuse as regression gate; do not modify |

---

## 10. Summary: unchanged / extend / missing / blockers

**Reuse unchanged (adopt as-is):**
- `OrderIntent`, `ExecutionReport`, `RiskReservation`, `ReservationCommit`, `EventEnvelope` contracts (idempotency key, fenced account, unknown-ack handling, purpose separation).
- `Shiva` durable claim + confirm lifecycle, `reconcile()`, `record()`, unknown-ACK hold, second Guardian fence.
- `SimulatedBroker` fixture lifecycle and transition validation.
- `MT5Connector` account-affine routing, `ExecutionAdapter` submit/modify/cancel/close/reconcile/order_check with truthful unknown reporting, strict identity verification.
- `GuardianState`, `GuardianLedger`, kill latch, `unresolved_portfolio`/`reconciliation_pending`.
- `RiskDecision.approved_quantity` cap, `ReservationCommit` coherence.
- Notification `NotificationEvent`/`NotificationOutbox`; dashboard `AccountView`/`ModuleView`.

**Extend existing implementation:**
- SHIVA: route `submit`'s adapter call through `ExecutionAdapter` (MT5) while preserving the Guardian-fenced durable claim; add broker-ACK and fill-confirmation timing spans; add durable intent→broker_order_id binding.
- MT5 `ExecutionAdapter.reconcile()`: match by intent id (comment/magic) not just symbol.
- MT5 `ExecutionAdapter`: durable cross-restart dedup is **not** adapter responsibility — keep SHIVA claim as source of truth.

**Genuinely missing:**
- Stop order type in `OrderIntent.order_type` (versioned ADR required).
- Durable intent→broker_order_id ownership table in SHIVA claim layer.
- Production broker-authenticated dispatch authority (`AdmissionProof.authorizes_dispatch == False` today).
- `ReservationStore`/`EventStore` storage implementations (protocol only).
- Cross-restart durable dedup at adapter layer (delegated to SHIVA claim).
- Multi-account concurrent-session safety evidence.
- Slippage measurement.

**Dependency & qualification blockers (must wait):**
1. Phase 7.7 integrated performance/capacity acceptance (p95 ≤50 ms / p99 ≤150 ms admission; eligible signal admission ≥97%; zero safety violations) — unresolved Guardian/maintenance evidence failures.
2. MT5 multi-account terminal qualification (outstanding).
3. MT5 partial-close qualification (C6 deferred; Stage C budget exhausted).
4. Authenticated broker identity, evidence custody, order/event namespaces, idempotency guarantees (PHASE_08_SHIVA_OFFLINE.md gate #3).
5. Stop-order contract extension via owner-approved ADR.
6. `.python-version`/`pyproject.toml`/`uv.lock` must not be modified (CPython 3.14.11 baseline preserved).

---

*Related: SHIVA_EXISTING_CAPABILITY_AUDIT.md, SHIVA_BROKER_INTEGRATION_DESIGN.md, SHIVA_IMPLEMENTATION_PLAN.md.*