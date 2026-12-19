# Phase 7.7 Closure — Shadow Guardian Validation & Freshness/Materiality Contract

**Status**: PROPOSAL ONLY — MUST NOT BE ACTIVATED. Non-authorizing research design for independent review.

**Mandatory constraints**: The existing authoritative `admission_guard()` remains unchanged. The shadow evaluator NEVER authorizes execution, reserves risk, modifies state, rewrites offers, increases quantity, bypasses missing/untrusted evidence, or overrides Guardian.

---

## 1. Shadow Evaluation Concept

### Example Scenario (from task brief)

| Field | Offer Preparation | Final Authorization | Proposed Risk |
|-------|-------------------|---------------------|---------------|
| Equity | 10,000 | 9,999 | — |
| Risk allowance | 500 | 499 | — |
| Proposed trade risk | — | — | 100 |

**Question**: Would a complete current-state risk evaluation still authorize the original proposed economic effect (risk=100)?

**Current semantics** (`admission_guard`): Evidence-version equality — if ANY of checkpoint/registry/reconciliation digests changed → `guardian_evidence_changed` refusal. The equity change from 10,000 → 9,999 would appear in a new checkpoint digest → refuse.

**Shadow semantics** (proposed): Re-evaluate all risk constraints against CURRENT verified evidence while preserving the ORIGINAL offer's economic effect (proposed risk=100, not resized).

### Shadow Decision Categories

| Outcome | Meaning | Authoritative Action |
|---------|---------|---------------------|
| `shadow_clear` | Current state still satisfies all constraints for original effect | Log for review; authoritative Guardian still decides |
| `shadow_material_change` | A firm rule/status/drawdown/margin change makes original effect non-compliant | Log with exact reason; authoritative refusal stands |
| `shadow_unknown` | Missing/untrusted evidence or unsupported change type | **Fail closed** — log; authoritative refusal stands |
| `shadow_stale` | Current evidence older than freshness window | Fail closed |

---

## 2. Shadow Evaluator Design (Non-Authorizing)

```python
@dataclass(frozen=True, slots=True)
class ShadowEvaluation:
    """Non-authorizing shadow result. NEVER becomes executable intent."""
    original_evidence_revision: tuple[str, ...]     # digests at offer preparation
    current_evidence_revision: tuple[str, ...]      # digests at evaluation time
    authoritative_outcome: tuple[str, str]          # (status, reason) from admission_guard
    shadow_outcome: str                             # shadow_clear | shadow_material_change | shadow_unknown | shadow_stale
    disagreement_reason: str | None                 # exact rule/constraint that differs
    original_signal_id: str
    original_expiry: datetime
    account_exposure: Decimal
    portfolio_exposure: Decimal
    rule_constraints: tuple[str, ...]               # all evaluated constraints
    protection_constraints: tuple[str, ...]         # halt/kill/fence status
```

### Evaluation Flow (Read-Only)

1. Load ORIGINAL offer evidence revisions (from `PolicyAdmission`)
2. Load CURRENT verified evidence (from `verified_exposure`, `integration_checkpoints`, `guardian_state`)
3. Evaluate the SAME rule set as `authorize()` against current state
4. Compare outcomes; classify disagreement
5. **Return data only. No writes. No reservations. No intent.**

---

## 3. Safety Classification (Proposed — For Independent Review)

### Firm Rule Changes

| Change Type | Classification | Rationale |
|-------------|----------------|-----------|
| New/stricter daily loss limit | **MATERIAL** | Directly affects allowable risk |
| Looser daily loss limit | **MATERIAL** | Denominator change; must not silently allow more |
| Consistency/trailing rule revision | **MATERIAL** | Changes drawdown calculation |
| Fee schedule change | **MATERIAL** | Affects net P&L and drawdown |
| Instrument eligibility list change | **MATERIAL** if instrument removed; **UNKNOWN** if added | Fail closed on additions |
| News/blackout window change | **MATERIAL** if new window covers offer | Fail closed |

### Account Status Changes

| Change Type | Classification |
|-------------|----------------|
| Account killed/halted | **MATERIAL** — absolute veto |
| Account reset by firm | **MATERIAL** — all prior evidence invalid |
| Session/lease expired | **MATERIAL** — no valid session |
| Lease renewed (same scope) | **NON-MATERIAL** if scope unchanged |
| Connection heartbeat stale | **MATERIAL** — evidence untrusted |

### Strategy Eligibility Changes

| Change Type | Classification |
|-------------|----------------|
| Strategy revoked | **MATERIAL** |
| Strategy approved (new) | **MATERIAL** — not grandfathered |
| Compatibility outcome changes accept↔resize | **MATERIAL** — sizing changes |
| Profile version bump (same rules) | **NON-MATERIAL** if rules digest unchanged |

### Drawdown Changes

| Change Type | Classification |
|-------------|----------------|
| Equity decrease (same session) | **NON-MATERIAL** if room remains ≥ proposed risk + buffer |
| Equity decrease below room | **MATERIAL** |
| Equity increase | **NON-MATERIAL** |
| Intraday threshold breach | **MATERIAL** — halt |
| End-of-day threshold breach | **MATERIAL** — halt |

### Exposure Changes

| Change Type | Classification |
|-------------|----------------|
| Own account exposure increase (peer commit) | **NON-MATERIAL** if portfolio limit still satisfied with original effect |
| Own account exposure increase beyond limit | **MATERIAL** |
| Peer account exposure change (shared portfolio) | **NON-MATERIAL** if portfolio total still within limit |
| Portfolio limit revised | **MATERIAL** |
| Exposure state `reconcile` (pending reconciliation) | **UNKNOWN** — fail closed |

### Margin Changes

| Change Type | Classification |
|-------------|----------------|
| Available margin decreases but ≥ requirement + buffer | **NON-MATERIAL** |
| Available margin below requirement + buffer | **MATERIAL** |
| Margin unavailable (`None`) | **MATERIAL** — fail closed |
| Margin reporting currency change | **UNKNOWN** — fail closed |

### Session and Lease Changes

| Change Type | Classification |
|-------------|----------------|
| Same session renewed before expiry | **NON-MATERIAL** |
| New session (different identity) | **MATERIAL** — evidence lineage broken |
| Lease expiry approaching (< freshness window) | **MATERIAL** for new offers |
| Fence/kill latch set | **MATERIAL** — absolute |

### Position and Reservation Changes

| Change Type | Classification |
|-------------|----------------|
| Position closed (exposure decreases) | **NON-MATERIAL** |
| Position opened by peer (exposure increases) | **NON-MATERIAL** if limits satisfied |
| Reservation expired without execution | **NON-MATERIAL** (room returns) |
| Reservation unknown/pending | **UNKNOWN** — fail closed |
| Duplicate intent detected | **MATERIAL** — must refuse |

### Halt and Protective States

| Change Type | Classification |
|-------------|----------------|
| Guardian mode healthy→any other | **MATERIAL** — absolute |
| Protective claim pending (unresolved) | **UNKNOWN** — fail closed |
| Protective action applied (position reduced) | **NON-MATERIAL** if exposure recomputed |
| Kill switch engaged | **MATERIAL** — absolute |
| Portfolio uncertainty (`shared_until` passed) | **MATERIAL** — fail closed |

### Evidence Freshness and Lineage

| Change Type | Classification |
|-------------|----------------|
| Checkpoint advanced (same sequence lineage, equity only) | **NON-MATERIAL** if drawdown room remains |
| Checkpoint sequence gap detected | **MATERIAL** — lineage broken |
| Registry/reconciliation revision bumped (same exposure values) | **NON-MATERIAL** if values identical |
| Registry/reconciliation with different exposure values | **MATERIAL** |
| Evidence older than `max_evidence_age_seconds` | **MATERIAL** — fail closed |
| Evidence from untrusted source | **MATERIAL** — fail closed |
| Mixed-lineage evidence (checkpoint from A, exposure from B) | **MATERIAL** — fail closed |

---

## 4. Freshness and Materiality Contract (PROPOSAL — NOT ACTIVATED)

### Freshness Contract

```python
@dataclass(frozen=True, slots=True)
class FreshnessContract:
    """Proposed evidence freshness requirements. NOT ACTIVATED."""
    # Evidence must be no older than this at authorization time
    max_evidence_age_seconds: int          # existing policy field; unchanged
    # Evidence must not expire before offer completes
    min_remaining_validity_ms: int         # proposed: 500ms for admission path
    # Evidence revisions must share a common lineage root
    lineage_root_required: bool            # proposed: True
    # Equity observations must be from same checkpoint chain
    same_checkpoint_chain: bool            # proposed: True
    # Exposure feeds must cover the same reconciliation window
    same_reconciliation_window: bool       # proposed: True
```

**Rules**:
1. All evidence (checkpoint, registry, reconciliation, quote) must be from the same session and same lineage root
2. Evidence timestamps must be within `max_evidence_age_seconds` of authorization time
3. Evidence must not expire during the bounded admission transaction (min_remaining_validity_ms)
4. Sequence continuity: checkpoint sequences must advance without gaps
5. Unknown lineage or mixed sources → fail closed

### Materiality Contract

```python
@dataclass(frozen=True, slots=True)
class MaterialityContract:
    """Proposed classification of evidence changes. NOT ACTIVATED."""
    # Changes that preserve the original economic effect authorization
    non_material_predicates: tuple[MaterialityPredicate, ...]
    # Changes that require fresh evaluation (default)
    material_by_default: bool  # True — unknown changes are material
```

**Classification algorithm** (proposed):

```
For each changed evidence dimension (checkpoint, registry, reconciliation, margin, quote, state):
    1. If dimension unchanged → non-material for this dimension
    2. If dimension changed:
       a. Check materiality predicate table for this dimension + change kind
       b. If predicate says NON-MATERIAL and post-change invariants hold → continue
       c. If predicate says MATERIAL → return material change
       d. If no predicate (unknown kind) → return unknown (fail closed)
    3. If all dimensions non-material → re-evaluate full risk computation
       against current state with ORIGINAL economic effect
    4. If re-evaluation passes → shadow_clear
    5. If re-evaluation fails → shadow_material_change (with exact constraint)
```

**Post-change invariants** (must ALL hold for non-material classification):
- Drawdown room ≥ original proposed risk + drawdown_buffer
- Portfolio exposure (all accounts) ≤ portfolio limit
- Account exposure + original risk ≤ account limit
- Available margin ≥ margin requirement + buffer
- All freshness constraints satisfied
- No protective/halt/kill/fence state active
- Session and lease valid
- Strategy still eligible with same compatibility outcome

---

## 5. Shadow Evaluator Implementation Sketch (READ-ONLY)

```python
def shadow_evaluate(
    db: sqlite3.Connection,
    admission: PolicyAdmission,
    prepared: PreparedAdmission,
    at: datetime,
) -> ShadowEvaluation:
    """
    Non-authorizing shadow evaluation. READ-ONLY: never writes, never reserves,
    never modifies state, never rewrites the offer, never increases quantity,
    never bypasses missing/untrusted evidence, never overrides admission_guard.
    """
    original_revs = (
        admission.checkpoint, admission.registry, admission.reconciliation
    )
    # Load current evidence (read-only queries only)
    current = current_evidence(db, admission.request.session, at)
    if current is None:
        return unknown("current_evidence_unavailable")
    current_revs = (current.checkpoint, current.registry, current.reconciliation)
    
    # Authoritative outcome (unchanged semantics)
    auth_clear, auth_reason = admission_guard(
        db, key, portfolio, admission.request, admission, at
    )
    
    # Classify each changed dimension
    for dim, (orig, cur) in enumerate(zip(original_revs, current_revs)):
        if orig == cur:
            continue
        kind = classify_change(db, dim, orig, cur)
        if kind is MATERIAL:
            return ShadowEvaluation(..., "shadow_material_change", reason=kind.reason)
        if kind is UNKNOWN:
            return ShadowEvaluation(..., "shadow_unknown", reason=kind.reason)
        # NON-MATERIAL: check post-change invariants
    
    # Full re-evaluation with original economic effect
    outcome = evaluate_risk_with_original_effect(db, admission, current, at)
    if outcome.clear:
        return ShadowEvaluation(..., "shadow_clear", ...)
    return ShadowEvaluation(..., "shadow_material_change", reason=outcome.reason)
```

### Hard Guarantees

| Guarantee | Mechanism |
|-----------|-----------|
| Never authorizes execution | Returns dataclass only; no `LedgerResult` with committed status |
| Never reserves risk | No calls to `reserve*` / `_write*` / `INSERT` / `UPDATE` |
| Never modifies account state | Read-only queries (`SELECT`) only |
| Never rewrites original offer | Original `PolicyAdmission` object passed through unchanged |
| Never increases quantity | Original sizing used verbatim in re-evaluation |
| Never bypasses missing evidence | Missing/untrusted → `shadow_unknown` |
| Never overrides Guardian | Authoritative outcome recorded alongside; shadow is advisory data only |

---

## 6. Recording Requirements (from task brief)

For every shadow evaluation, record:

| Field | Source |
|-------|--------|
| Original evidence revision | `admission.checkpoint/registry/reconciliation` digests |
| Current verified evidence revision | Fresh queries at evaluation time |
| Existing Guardian outcome | `admission_guard()` result (unchanged semantics) |
| Shadow evaluation outcome | `shadow_clear` / `shadow_material_change` / `shadow_unknown` / `shadow_stale` |
| Exact disagreement reason | Rule/constraint identifier + values |
| Original signal identity | `admission.request.signal.signal_id` |
| Original expiry | `admission.request.signal.expires_at` |
| Account exposure | `verified_exposure.external` for account |
| Portfolio exposure | `verified_portfolio.external` for portfolio |
| All applicable rule constraints | Firm policy digests + evaluated outcomes |
| All protection constraints | Guardian mode, latch, fence, kill states |

---

## 7. Review Requirements Before Any Activation

1. **Independent review** of the materiality classification table (Section 3)
2. **Owner approval** of the freshness contract parameters (Section 4)
3. **Parity evidence**: shadow must agree with authoritative Guardian on all existing test fixtures (no case where shadow_clear but authoritative refuses for a material reason)
4. **Fail-closed verification**: all unknown/unsupported cases return `shadow_unknown`
5. **No-authorization proof**: property test that shadow evaluator performs zero writes
6. **Decision record**: new ADR required before any production use
7. **Activation is separately authorized** — this document is research only

---

## 8. Restrictions Compliance

| Restriction | Compliance |
|-------------|------------|
| Never authorize execution | ✅ Returns evaluation dataclass only |
| Never reserve real operational risk | ✅ No reservation calls |
| Never modify authoritative account state | ✅ Read-only |
| Never rewrite original offer | ✅ Pass-through |
| Never increase quantity | ✅ Original sizing |
| Never bypass missing/untrusted evidence | ✅ Fail closed |
| Never override Guardian | ✅ Advisory only; authoritative outcome preserved |
| Unknown changes fail closed | ✅ `shadow_unknown` default |
| Not activated | ✅ Proposal only, awaiting independent review |