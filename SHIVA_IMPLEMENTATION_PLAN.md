# SHIVA Broker Integration — Implementation Plan

**Repository:** TRISHUL V2 — https://github.com/parthmotwani784-lang/Trishul-v2
**Audit baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`
**Branch:** `feature/shiva-broker-integration` (worktree `TRISHUL-V2-shiva-integration`)
**Plan mode:** design-gate output only — **no implementation of live execution**, no broker connection, no demo/live orders, no modification of existing source, no dependency installs.
**Date:** 2026-12-25
**Depends on:** `SHIVA_EXISTING_CAPABILITY_AUDIT.md`, `SHIVA_REUSE_MATRIX.md`, `SHIVA_BROKER_INTEGRATION_DESIGN.md`
**Next gate:** owner approval of all four documents before any implementation work begins.

---

## 0. Purpose of this plan

Converts the broker-integration design into an actionable, gated implementation plan. It specifies:

1. The proposed implementation file inventory (new files only; no existing file touched).
2. The behavioral test matrix (offline, deterministic).
3. Phase 7.7 and MT5 dependency gates.
4. Offline / demo / production qualification boundaries.
5. What can proceed independently vs. what must wait for Phase 7.7 and adapter qualification.

No production code is written or run under this plan. Implementation starts only after owner approval of this plan and the three accompanying documents.

---

## 1. Constraints carried into the plan

- Read-only w.r.t. existing SHIVA / Risk Authority / Guardian / MAM / A24 / Phase 7.7 / MT5 adapter / frozen V11 / main.
- Do not modify `.python-version`, `pyproject.toml`, or `uv.lock`.
- Preserve the official CPython 3.14.11 baseline.
- No connection to MT5 or any broker; no demo or live order submission.
- No modification of active databases or historical archives; no heavy benchmarks.
- Offline mocks are the default; never expose secrets or account identifiers; use synthetic fixtures.
- No automatic next phase; each gate requires explicit owner approval.

---

## 2. Proposed implementation file inventory (all new, none exist yet)

All files are under the new SHIVA worktree. None of them modify an existing tracked file. Every path is relative to `TRISHUL-V2-shiva-integration`.

### New SHIVA ports (domain boundary)

| File | Purpose |
|------|---------|
| `src/trishul/shiva/ports/__init__.py` | Ports package marker |
| `src/trishul/shiva/ports/broker.py` | `BrokerPort` protocol (`submit`, `reconcile`, `modify`, `cancel`, `close_position`) returning `BrokerResult`; `BrokerResult` named tuple |
| `src/trishul/shiva/ports/events.py` | Execution observability event schema (notification payloads for `shiva.execution.*`) — read-only definitions |

### New SHIVA adapter shim (SHIVA-owned; MT5 adapter NOT modified)

| File | Purpose |
|------|---------|
| `src/trishul/shiva/adapters/__init__.py` | Adapters package marker |
| `src/trishul/shiva/adapters/mt5_shim.py` | SHIVA-side shim mapping `BrokerPort` → MT5 `ExecutionAdapter` methods; `ExecutionResult` → `BrokerResult`; identity verification delegation; demo-only constructor guard; **does not import or call production MT5 transport** |
| `src/trishul/shiva/adapters/mt5_shim_test.py` | Offline unit tests using `MockTransport` / `SimulatedBroker` substitutes only |

### SHIVA broker evidence correlation (SHIVA-owned; no persistence backend)

| File | Purpose |
|------|---------|
| `src/trishul/shiva/broker_evidence.py` | Broker evidence correlation helpers: intent→broker ticket/event key building, report matching, ambiguous same-symbol match detection (returns "unresolved", never auto-picks). |

### Tests (offline, deterministic, new files)

| File | Purpose |
|------|---------|
| `tests/unit/shiva/test_broker_port.py` | `BrokerPort` contract validation (unknown cannot carry cumulative_quantity; `validate_for` fencing; typed op params) |
| `tests/unit/shiva/test_mt5_shim.py` | Shim result-mapping against offline substitutes (accepted / rejected / unknown / duplicate; echo > requested → unknown; account mismatch) |
| `tests/unit/shiva/test_broker_evidence.py` | Evidence correlation helpers (intent→broker key; same-symbol ambiguity stays unresolved; conflicting evidence not auto-resolved) |
| `tests/unit/shiva/test_phase1_regression.py` | Existing `test_shiva.py` regression behavior preserved against substitutes |
| `tests/unit/shiva/test_import_boundary.py` | Assert production MT5 transport not imported by SHIVA Phase 1 modules |
| `tests/unit/shiva/test_observability.py` | `NotificationEvent` deduplication key; read-only `ModuleView`/`AccountView` emission |

### Design documents (this gate)

| File | Purpose |
|------|---------|
| `SHIVA_EXISTING_CAPABILITY_AUDIT.md` | Completed |
| `SHIVA_REUSE_MATRIX.md` | Completed |
| `SHIVA_BROKER_INTEGRATION_DESIGN.md` | Completed |
| `SHIVA_IMPLEMENTATION_PLAN.md` | This document |

### Files explicitly NOT in this plan (existing, untouched)

- `src/trishul/shiva/execution.py`, `simulator.py`, `__init__.py` — no changes yet.
- `src/trishul/adapters/mt5/execution.py` (and siblings) — MT5 adapters not modified.
- `src/trishul/risk/`, `src/trishul/guardian/`, `src/trishul/a24/`, `src/trishul/mam/` — no changes.
- `contracts/*.py` — no silent contract changes (stop-order type requires separate versioned ADR).

---

## 3. Behavioral test matrix (offline, deterministic)

All tests run offline against `SimulatedBroker` / `MockTransport` substitutes. No broker, no network, no live data.

| ID | Scenario | Guard | Expected outcome | File |
|----|----------|-------|------------------|------|
| T1 | Market order, accepted report | reservation reserved, Guardian healthy | claim→confirmed; exposure cleared; `adapter_ns` recorded > 0 | test_lifecycle_recovery.py |
| T2 | Lost acknowledgement (`None` from broker) | claim CLAIMED | status=`unknown`; claim held; `broker.calls == 1`; no resubmit | test_lifecycle_recovery.py |
| T3 | Lost ACK then `reconcile()` returns matching broker report | claim still CLAIMED | reconcile applies witnessed report → CONFIRMED; no additional submission | test_lifecycle_recovery.py |
| T4 | Restart recovery: new `Shiva` on same durable DB with unresolved claim | claim CLAIMED (held) | `reconcile()` read-only lookup; apply broker evidence → CONFIRMED or stays held; never resubmits ambiguous submission | test_lifecycle_recovery.py |
| T5 | Duplicate submit same `(account, intent_id)` | claim exists | `reconcile_original_claim`; no re-execution; adapter not called again | test_lifecycle_recovery.py |
| T6 | Stale / expired intent | `created_at` outside fence | denied before adapter call | test_broker_port.py |
| T7 | Guardian kill latched | Guardian `mode != healthy` or `latch` set | denied; `claim_guardian_changed`; adapter not called; uncertainty preserved | test_lifecycle_recovery.py |
| T8 | Forged report (wrong account/intent/purpose) | `report.validate_for(intent)` fails | `simulated_evidence_mismatch` / `execution_scope_mismatch`; claim untouched | test_broker_port.py |
| T9 | Shared portfolio peer blocked on unresolved exposure | `unresolved_portfolio_exposure` set | peer `reserve_policy` → blocked; no cross-account state leakage | test_account_isolation.py |
| T10 | Partial fill then cancel | cumulative adjusted transactionally | `partial_fill` → `filled`/`canceled`; reservation adjusted atomically | test_lifecycle_recovery.py |
| T11 | Broker echo volume > requested on partial close | echo mismatch | `unknown`; no fill quantities fabricated; reconcile required | test_mt5_shim.py |
| T12 | Notification event emission | lifecycle transition | `NotificationEvent(source_module="shiva", deduplication_key account-scoped)` emitted; read-only; dashboard `ModuleView`/`AccountView` values never invent zeroes | test_observability.py |
| T13 | Account-affine routing | two distinct accounts | separate connector sessions; no cross-account claim visibility | test_account_isolation.py |
| T14 | Shim result mapping | offline substitute `ExecutionResult` | each status (`accepted`/`rejected`/`unknown`/`duplicate`) maps to correct `BrokerResult` | test_mt5_shim.py |

**Test rule:** no test asserts broker-exactly-once semantics. Unknown outcomes are treated as uncertainty. Every test that touches `Shiva.submit` keeps `SimulatedBroker` (existing constructor guard intact) unless it explicitly exercises the shim through `MockTransport`.

---

## 4. Phased implementation plan (gated)

Each phase requires explicit owner approval before the next begins. Phase 0 is this design gate.

### Phase 0 — Audit and design gate (current)

| Step | Work | Status |
|------|------|--------|
| 0.1 | Capability audit (`SHIVA_EXISTING_CAPABILITY_AUDIT.md`) | Done |
| 0.2 | Reuse matrix (`SHIVA_REUSE_MATRIX.md`) | Done |
| 0.3 | Broker integration design (`SHIVA_BROKER_INTEGRATION_DESIGN.md`) | Done |
| 0.4 | Implementation plan (`SHIVA_IMPLEMENTATION_PLAN.md`) | This document |
| 0.5 | Owner approval of all four documents | PENDING |

**Exit criteria:** owner approves documents; no source modified; no broker contact.

### Phase 1 — Offline port, shim, and schema definition (proposed; not approved)

| Step | Work | Gate |
|------|------|------|
| 1.1 | Add `src/trishul/shiva/ports/broker.py` (`BrokerPort`, `BrokerResult`) | Phase 0 approval |
| 1.2 | Add `src/trishul/shiva/ports/events.py` (read-only event schema) | Phase 0 approval |
| 1.3 | Add `src/trishul/shiva/adapters/mt5_shim.py` (SHIVA-owned shim over MT5 `ExecutionAdapter`; MT5 adapter not modified; demo-only constructor guard) | Phase 0 approval |
| 1.4 | Add `src/trishul/shiva/schema/claim_extension.sql` (additive columns only) | Phase 0 approval |
| 1.5 | Write offline unit tests (T1–T14) against `SimulatedBroker` / `MockTransport` | Phase 0 approval |
| 1.6 | Run offline tests; verify zero existing tests regressed | All tests green offline |

**Exit criteria:** offline tests pass; no existing file modified; no MT5 production transport imported by SHIVA path; no broker contact.

### Phase 2 — Durable claim extension coordination (gated on Phase 1 + Phase 7.7 + MT5 qualification)

| Step | Work | Gate |
|------|------|------|
| 2.1 | Wire `BrokerPort`-based dispatch into SHIVA claim lifecycle (claim → submit → reconcile → confirm) | Phase 1 complete + owner approval |
| 2.2 | Persist `broker_order_id` / `broker_event_id` only from authenticated broker reports | Phase 7.7 admission acceptance + MT5 demo qualification |
| 2.3 | Implement restart reconciliation using durable claim as source of truth | Phase 2.1 + 2.2 |
| 2.4 | Add `broker_coordinator.py` production path (replacing placeholder) | Phase 2.3 + owner approval |

**Entry gate:** Phase 7.7 qualification complete (Guardian/maintenance evidence failures resolved; p95 ≤50 ms / p99 ≤150 ms admission met); MT5 adapter Stage C complete incl. partial close (C6) and durable cross-restart dedup evidence.

**Exit criteria:** offline lifecycle + recovery tests pass end-to-end; safety invariants S1–S13 verified offline.

### Phase 3 — Demo qualification (separate owner approval)

| Step | Work | Gate |
|------|------|------|
| 3.1 | MT5 demo execution through shim (Stage C completion) | MT5 multi-account terminal qualification evidence; separate owner approval |
| 3.2 | Unknown-outcome reconciliation against real broker state (no blind retry) | Phase 2 complete |
| 3.3 | Demo performance measurement (dispatch / adapter / ack / fill / reconcile / slippage spans) | demo qualification boundary |

**Entry gate:** Phase 2 complete + owner approval for demo connection. **Never** demo/live orders without explicit per-action authorization.

### Phase 4 — Production (separate owner approval)

| Step | Work | Gate |
|------|------|------|
| 4.1 | Authenticated broker evidence custody and fencing | Phase 3 demo qualification |
| 4.2 | Production dispatch authority (`AdmissionProof.authorizes_dispatch` evidence path) | owner approval of production authority |
| 4.3 | Stop-order contract extension via versioned ADR | owner-approved ADR |
| 4.4 | Production launch | PHASE_08_SHIVA_OFFLINE.md gates #1–#3; Phase 15/16 owner approval |

---

## 5. Dependency gates

### Phase 7.7 dependency gates (from Candidate A, commit `302be965`, frozen)

| Gate | Requirement | Current state | Blocks |
|------|-------------|---------------|--------|
| G7-1 | Single-account admission p95 ≤50 ms, p99 ≤150 ms | Incomplete | Phase 2 dispatch |
| G7-2 | Eligible signal admission ≥97% | Incomplete | Phase 2 dispatch |
| G7-3 | Zero mandatory safety violations | Guardian/maintenance evidence failures unresolved | Phase 2 dispatch |
| G7-4 | Rolling occupancy at ROLLING_VERSION 7 qualified | Incomplete | Phase 2 dispatch |

Phase 7.7 internal admission latency is **not** conflated with external broker acknowledgement latency; targets above are internal-only and do not apply to broker-backed stages.

### MT5 adapter family dependency gates (from `feature/mt5-adapter-family`, commit `abb5834`, frozen)

| Gate | Requirement | Current state | Blocks |
|------|-------------|---------------|--------|
| G5-1 | Stage C demo: 5/5 submissions, 0 positions/orders remaining | Complete | Phase 3 demo |
| G5-2 | Partial close (C6) qualification | Deferred | Phase 3 demo |
| G5-3 | Durable cross-restart deduplication | Outstanding | Phase 2 durable claim binding |
| G5-4 | Multi-account terminal qualification | Outstanding | Phase 2 multi-account; Phase 3 demo |
| G5-5 | Successful order modification and partial-close qualification | Outstanding | Phase 3 demo |
| G5-6 | Hosted CI failures | Unresolved | Phase 3 demo |

### Other frozen workstreams (interfaces only)

- Prop Firm Simulator (PR #26), Dashboard Backend (PR #30), System Launcher (PR #31), Notification System (PR #24), Night Backtester (PR #22): inspect interfaces only; no modification or merge.

---

## 6. Offline / demo / production qualification boundaries

| Boundary | Permitted under this plan | Required gate to cross |
|----------|---------------------------|------------------------|
| Offline (`SimulatedBroker`, `MockTransport`, synthetic fixtures) | ✅ All design, port, shim, schema, test work | Phase 0 owner approval |
| MT5 demo read-only (Stage A/B, already qualified) | ✅ Already done on adapter branch (frozen; not modified) | None — branch frozen |
| MT5 demo execution (Stage C, 5/5 done) | ❌ Not in scope; separate owner approval | Stage C budget exhausted (5/5); new approval |
| Multi-account MT5 | ❌ Not evidenced | MT5 multi-account terminal qualification |
| Live / production | ❌ Not authorized | Phase 15/16 owner approval; PHASE_08 gates #1–#3 |

---

## 7. Work that proceeds independently vs. work that waits

**Independent (can proceed after Phase 0 approval, offline only):**
- `ports/broker.py`, `ports/events.py` definitions.
- `adapters/mt5_shim.py` shim over offline substitutes.
- `schema/claim_extension.sql` additive DDL (no live data touched).
- Offline unit tests T1–T14 against `SimulatedBroker` / `MockTransport`.
- Read-only notification/dashboard event definitions.

**Waiting on Phase 7.7 (Guardian/maintenance evidence; admission targets):**
- Production dispatch wiring into SHIVA claim lifecycle (Phase 2.1).
- Durable `broker_order_id`/`broker_event_id` persistence from authenticated broker reports (Phase 2.2).

**Waiting on MT5 adapter qualification (C6 partial close, cross-restart dedup, multi-account):**
- Demo execution through shim (Phase 3).
- Multi-account connector sessions in one process (requires evidence; do not assume safe).
- Slippage measurement baseline (missing capability; to be defined with broker evidence).

**Waiting on separate owner approval (no automatic promotion):**
- Any broker connection, demo or live order submission (Phase 3+).
- Production dispatch authority and stop-order contract extension (Phase 4).
- Phase promotion itself.

---

## 8. Safety statement for the plan

This plan introduces no execution authority beyond what exists today: SHIVA consumes authorization (never issues it), Guardian and Risk Authority remain authoritative, unknown outcomes are holds not permissions, protective actions remain on the independent Guardian path, no automatic liquidation is introduced, and no broker connection or order is made under this plan. Broker-backed dispatch is explicitly gated on Phase 7.7 qualification, MT5 adapter/multi-account qualification, and separate owner approval of authenticated dispatch authority. Every phase entry requires explicit owner sign-off; no automatic next phase.

---

*Related: SHIVA_EXISTING_CAPABILITY_AUDIT.md, SHIVA_REUSE_MATRIX.md, SHIVA_BROKER_INTEGRATION_DESIGN.md. Stop here — await owner approval before implementation.*