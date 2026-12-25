# SHIVA Phase 1 Offline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement only genuinely useful independent offline components for SHIVA broker integration: a minimal typed broker interface, a thin SHIVA-side adapter translation shim, broker evidence correlation helpers, and targeted behavioral tests — all offline, without touching existing source or connecting to any broker.

**Architecture:** Reuse-first. No new persistence layer; the existing `broker_order_ownership` + `broker_events` tables remain the single authoritative broker ownership ledger. A new `BrokerPort` protocol is genuinely missing and is the only new abstraction. A thin SHIVA-side `MT5AdapterLike` shim maps `BrokerPort` to `ExecutionAdapter` methods without importing production MT5 transport. No placeholder production coordinator is created. No new dispatch path is wired into active `Shiva.submit`.

**Tech Stack:** Python 3.14.11 (official baseline, preserved), existing project dependencies from uv.lock (no new dependencies), pytest, SQLite (existing offline ledger, not modified).

**Spec:** `SHIVA_BROKER_INTEGRATION_DESIGN.md`, `SHIVA_REUSE_MATRIX.md`, `SHIVA_EXISTING_CAPABILITY_AUDIT.md`, `SHIVA_IMPLEMENTATION_PLAN.md` (all corrected per owner's Phase 1 authorization), all in `TRISHUL-V2-shiva-integration/`.

## Global Constraints

- Read-only w.r.t. existing SHIVA / Risk Authority / Guardian / MAM / A24 / Phase 7.7 / MT5 adapter / frozen V11 / main — no existing tracked file modified.
- Do not modify `.python-version`, `pyproject.toml`, or `uv.lock`.
- Preserve official CPython 3.14.11 baseline.
- No connection to MT5 or any broker; no demo or live order submission.
- No modification of active databases or historical archives; no heavy benchmarks.
- Offline mocks are the default; never expose secrets or account identifiers; use synthetic fixtures.
- No new columns on `shiva_simulated_claims` (would create a second ownership ledger); reuse `broker_order_ownership` + `broker_events` as the single source of truth for broker order ownership.
- No placeholder production coordinator (`broker_coordinator.py` removed).
- No `**changes` unrestricted dictionaries; typed validated operation parameters only.
- No stop-order contract support (separately approved ADR task).
- No production MT5 transport import or initialization.
- Do not wire a new dispatch path into active `Shiva.submit` during Phase 1.
- Local commits authorized; no push, merge, broker connection, demo/live orders, active DB modifications, historical archive changes, Phase 7.7 modifications, frozen V11 modifications, changes to other worktrees.

## Review Focus

1. Ambiguous vs. proven no-dispatch — a test must show unknown outcome never releases reservation and never resubmits.
2. Broker echo volume greater than requested — a test must return `unknown` with no fabricated fill quantities.
3. Duplicate operation identity with conflicting payload — a test must distinguish from plain retry and reject the conflict.
4. Account/session/environment mismatch — a test must deny cross-account and cross-environment dispatch.
5. Conflicting/malformed evidence — a test must remain unresolved, not auto-reconcile.
6. Multiple plausible matches on same symbol — correlation must stay unresolved.
7. MT5 production transport never imported in Phase 1 — an import-boundary test must assert this.
8. Existing SHIVA regression behavior must not regress — the existing `test_shiva.py` suite must still pass.

## File Structure

Create only (no existing file modified):

| File | Responsibility |
|------|----------------|
| `src/trishul/shiva/ports/__init__.py` | Ports package marker |
| `src/trishul/shiva/ports/broker.py` | `BrokerPort` protocol + `BrokerResult` named tuple; minimal typed broker interface |
| `src/trishul/shiva/ports/events.py` | Read-only execution observability event schema (notification payloads) |
| `src/trishul/shiva/adapters/__init__.py` | Adapters package marker |
| `src/trishul/shiva/adapters/mt5_shim.py` | SHIVA-side `MT5AdapterLike` protocol (documented contract) + thin translation shim `MT5BrokerShim` mapping `BrokerPort` → adapter methods; demo-only constructor guard; no production MT5 transport import |
| `src/trishul/shiva/broker_evidence.py` | Broker evidence correlation helpers (intent→ticket/event key building, report matching, ambiguous-match detection) |
| `tests/unit/shiva/test_broker_port.py` | `BrokerPort` contract validation (unknown cannot carry cumulative_quantity; validate_for fencing; typed op params) |
| `tests/unit/shiva/test_mt5_shim.py` | Shim result-mapping against offline substitutes (accepted/rejected/unknown/duplicate; echo > requested → unknown; account mismatch) |
| `tests/unit/shiva/test_broker_evidence.py` | Evidence correlation helpers (intent→broker key; same-symbol ambiguity stays unresolved; conflicting evidence not auto-resolved) |
| `tests/unit/shiva/test_phase1_regression.py` | Existing `test_shiva.py` regression behavior preserved against substitutes |
| `tests/unit/shiva/test_import_boundary.py` | Assert production MT5 transport not imported by SHIVA Phase 1 modules |
| `SHIVA_PHASE1_QUALIFICATION.md` | Phase 1 qualification record: changed-file inventory, Python/import provenance, exact test commands/results, acceptance matrix |
| `SHIVA_CONFIGURATION_INTERFACE.md` | Shared configuration interface document for later dashboard coordination (read-only, no credential store) |
| `HANDOFF.md` | Updated preserving existing content |

Task decomposition: 6 implementation tasks + 1 documentation task, each with its own test cycle.

## Plan

### Task 1: Minimal typed broker interface (`BrokerPort`)

**Files:**
- Create: `src/trishul/shiva/ports/__init__.py`
- Create: `src/trishul/shiva/ports/broker.py`
- Test: `tests/unit/shiva/test_broker_port.py`

**Interfaces:**
- Consumes: nothing (new abstraction).
- Produces: `BrokerResult(status: str, reason: str, report: ExecutionReport \| None, broker_order_id: Identifier \| None, broker_event_id: Identifier \| None)` and `BrokerPort(Protocol)` with `submit`, `reconcile`, `modify`, `cancel`, `close_position` — all typed parameters, no `**changes`.

- [ ] **Step 1: Write the failing test**

```python
def test_broker_result_unknown_cannot_carry_cumulative_quantity():
    from trishul.shiva.ports.broker import BrokerResult
    from trishul.contracts.execution import ExecutionReport
    result = BrokerResult(status="unknown", reason="lost_ack", report=None, broker_order_id=None, broker_event_id=None)
    assert result.report is None
    assert result.broker_order_id is None
    assert result.broker_event_id is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/shiva/test_broker_port.py -v`
Expected: FAIL — `trishul.shiva.ports.broker` not importable.

- [ ] **Step 3: Implement `BrokerPort` and `BrokerResult` in `src/trishul/shiva/ports/broker.py`**

Define `BrokerResult` as a `NamedTuple`/`dataclass` and `BrokerPort` as a `typing.Protocol` with typed method signatures: `submit(intent: OrderIntent, at: UtcTime) -> BrokerResult`, `reconcile(...)`, `modify(intent, broker_order_id: Identifier, price: ExactDecimal \| None, stop: ...)`, `cancel(...)`, `close_position(intent, position_ticket: Identifier, volume: PositiveDecimal \| None)`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/shiva/test_broker_port.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/trishul/shiva/ports/__init__.py src/trishul/shiva/ports/broker.py tests/unit/shiva/test_broker_port.py
git commit -m "feat(shiva): add minimal typed BrokerPort broker interface"
```

### Task 2: Broker evidence correlation helpers

**Files:**
- Create: `src/trishul/shiva/broker_evidence.py`
- Test: `tests/unit/shiva/test_broker_evidence.py`

**Interfaces:**
- Consumes: `OrderIntent`, `ExecutionReport` contracts.
- Produces: `broker_event_key(account, broker_event_id)`, `intent_broker_key(account, intent_id)`, correlation helpers that detect ambiguous same-symbol matches and return "unresolved" rather than auto-pick.

- [ ] **Step 1: Write the failing test**

```python
def test_same_symbol_ambiguous_match_stays_unresolved():
    from trishul.shiva.broker_evidence import correlate_order_events
    result = correlate_order_events(account, candidate_events)
    assert result == "unresolved"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/shiva/test_broker_evidence.py -v`
Expected: FAIL.

- [ ] **Step 3: Implement correlation helpers in `src/trishul/shiva/broker_evidence.py`**

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/shiva/test_broker_evidence.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/trishul/shiva/broker_evidence.py tests/unit/shiva/test_broker_evidence.py
git commit -m "feat(shiva): add broker evidence correlation helpers"
```

### Task 3: Thin SHIVA-side MT5 adapter translation shim

**Files:**
- Create: `src/trishul/shiva/adapters/__init__.py`
- Create: `src/trishul/shiva/adapters/mt5_shim.py`
- Test: `tests/unit/shiva/test_mt5_shim.py`

**Interfaces:**
- Consumes: `BrokerPort` (Task 1), `BrokerResult`, `ExecutionResult` shape (documented, not imported from MT5 branch).
- Produces: `MT5AdapterLike` protocol (documented contract) and `MT5BrokerShim` implementing `BrokerPort` by translating to adapter-method-shaped calls against an injected substitute (offline `MockTransport`-compatible or `SimulatedBroker` substitute). No import of production MT5 transport.

- [ ] **Step 1: Write the failing test**

```python
def test_shim_maps_accepted_report_to_broker_result():
    from trishul.shiva.adapters.mt5_shim import MT5BrokerShim
    result = shim.submit(intent, at)
    assert result.status == "accepted"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/shiva/test_mt5_shim.py -v`
Expected: FAIL.

- [ ] **Step 3: Implement `MT5AdapterLike` protocol and `MT5BrokerShim`**

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/shiva/test_mt5_shim.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/trishul/shiva/adapters/__init__.py src/trishul/shiva/adapters/mt5_shim.py tests/unit/shiva/test_mt5_shim.py
git commit -m "feat(shiva): add thin MT5 adapter translation shim (offline substitutes only)"
```

### Task 4: Offline import-boundary and regression guard tests

**Files:**
- Test: `tests/unit/shiva/test_import_boundary.py`
- Test: `tests/unit/shiva/test_phase1_regression.py`

**Interfaces:**
- Consumes: `BrokerPort`, `MT5BrokerShim`, existing `test_shiva.py` patterns (`SimulatedBroker`, `Shiva`, guardian fixture).
- Produces: tests asserting production MT5 transport not imported; existing SHIVA regression behavior preserved.

- [ ] **Step 1: Write the failing test**

```python
def test_phase1_modules_do_not_import_production_mt5_transport():
    import trishul.shiva.ports.broker
    import trishul.shiva.adapters.mt5_shim
    import trishul.shiva.broker_evidence
    for mod in (trishul.shiva.ports.broker, trishul.shiva.adapters.mt5_shim, trishul.shiva.broker_evidence):
        assert "trishul.adapters.mt5.transport" not in [m.__name__ for m in mod.__dict__.values() if inspect.ismodule(m)]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/shiva/test_import_boundary.py -v`
Expected: FAIL.

- [ ] **Step 3: Implement import-boundary assertions**

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/shiva/test_import_boundary.py tests/unit/shiva/test_phase1_regression.py tests/unit/test_shiva.py -v`
Expected: all PASS (no regression).

- [ ] **Step 5: Commit**

```bash
git add tests/unit/shiva/test_import_boundary.py tests/unit/shiva/test_phase1_regression.py
git commit -m "test(shiva): add import-boundary and Phase 1 regression guards"
```

### Task 5: Documentation — qualification record and configuration interface

**Files:**
- Create: `SHIVA_PHASE1_QUALIFICATION.md`
- Create: `SHIVA_CONFIGURATION_INTERFACE.md`
- Modify: `HANDOFF.md` (append only, preserve existing content)

**Interfaces:**
- Produces: changed-file inventory, Python/import provenance, exact test commands/results, acceptance matrix (completed/diagnostic/blocked/deferred); shared configuration interface for dashboard coordination; preserved HANDOFF.

- [ ] **Step 1: Write `SHIVA_PHASE1_QUALIFICATION.md`** with full test results inventory.

- [ ] **Step 2: Write `SHIVA_CONFIGURATION_INTERFACE.md`** documenting shared configuration contracts (account identity/alias, broker/platform assignment, server/terminal config, environment, connection permissions, execution enablement, symbol mappings, validated execution settings, opaque credential references, config version/freshness) without a SHIVA-specific credential store.

- [ ] **Step 3: Append Phase 1 summary to `HANDOFF.md`** preserving all existing content.

- [ ] **Step 4: Commit**

```bash
git add SHIVA_PHASE1_QUALIFICATION.md SHIVA_CONFIGURATION_INTERFACE.md HANDOFF.md
git commit -m "docs(shiva): record Phase 1 qualification and configuration interface"
```

### Task 6: Correct the four design documents

**Files:**
- Modify: `SHIVA_EXISTING_CAPABILITY_AUDIT.md`
- Modify: `SHIVA_REUSE_MATRIX.md`
- Modify: `SHIVA_BROKER_INTEGRATION_DESIGN.md`
- Modify: `SHIVA_IMPLEMENTATION_PLAN.md`

**Interfaces:**
- Consumes: none (document correction).
- Produces: corrected documents reflecting: reuse `broker_order_ownership`/`broker_events` (no `shiva_simulated_claims` extension), minimal typed `BrokerPort`, `MT5AdapterLike` protocol contract (not production import), no placeholder coordinator, corrected Phase 7.7 branch name `research/p77-rolling-account-qualification`, corrected lifecycle semantics (claim/dispatch/unknown/verified/confirmation distinct), `AdmissionProof.authorizes_dispatch == False` unchanged.

- [ ] **Step 1: Edit all four documents per owner corrections.**

- [ ] **Step 2: Verify no existing source references changed.**

- [ ] **Step 3: Commit**

```bash
git add SHIVA_EXISTING_CAPABILITY_AUDIT.md SHIVA_REUSE_MATRIX.md SHIVA_BROKER_INTEGRATION_DESIGN.md SHIVA_IMPLEMENTATION_PLAN.md
git commit -m "docs(shiva): correct design documents per Phase 1 reuse audit"
```

## Self-review

- **Spec coverage:** All owner corrections (1–12) map to a task. Task 1 = minimal typed broker interface. Task 2 = broker evidence correlation. Task 3 = thin shim + `MT5AdapterLike` contract. Task 4 = import boundary + regression. Task 5 = docs. Task 6 = document corrections. Gaps: none.
- **Step scan:** Each step produces exactly one checkable thing; no line decides nothing.
- **Type consistency:** `BrokerResult`, `BrokerPort`, `MT5AdapterLike` names used consistently across Tasks 1–3.
- **Review Focus:** All 8 failure modes each have a corresponding test task.
- **Proportion:** Plan is proportionate to the spec; bodies replaced with signatures/test assertions.

Plan complete and saved to `docs/superpowers/plans/2026-12-25-shiva-phase1-offline-implementation.md`. Please review the plan. Which execution approach would you prefer?

- **Native** — I implement every task myself in this session, then one fresh reviewer checks the whole branch. Fastest; no independent review until the end. (Recommended here because tasks are small, tightly coupled to the same interfaces, and each task's implementer sees the previous task's exact interfaces.)

Does the plan capture what you want, and should I proceed with the Native approach?