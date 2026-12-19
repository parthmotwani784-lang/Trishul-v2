# Phase 7.7 Closure — Guardian Partitioning Research

**Status**: Research configurations only; NOT approved for production. Single canonical Guardian implementation preserved.

**Sources**: 
- `src/trishul/risk_authority/guardian.py:GuardianLedger` — multi-account state
- `src/trishul/risk_authority/guardian_store.py` — admission_guard portfolio checks
- `src/trishul/risk_authority/exposure_index.py` — portfolio exposure aggregation
- `docs/research/phase-07-7-publication/REPORT.md` — atomic publication worsened shared admission

---

## 1. Current Architecture

### Single GuardianLedger (All Accounts)
- One `guardian_state` table (account → GuardianState digest)
- One `guardian_observations` table (account, session, sequence → digest)
- One `guardian_policy` table (account → policy digest)
- `admission_guard()` checks portfolio-wide uncertainty (lines 139-153):
  - Any account with `shared_until <= at` → `guardian_portfolio_uncertain`
  - Any account with unresolved protective/reservation → `guardian_portfolio_uncertain`
- `portfolio_exposure()` requires ALL accounts `state='ready'`

**Problem**: All accounts in a portfolio share fate. One account's maintenance invalidates ALL.

---

## 2. Research Configurations (Task 6 Requirements)

| Configuration | Description | Shared Risk Dependencies |
|---------------|-------------|--------------------------|
| **1×100** | Single shared domain, 100 accounts | Maximum coupling — current baseline |
| **2×50** | Two independent 50-account domains | Split by actual shared limits |
| **4×25** | Four independent 25-account domains | Natural prop firm groups |
| **10×10** | Ten independent 10-account domains | Fine-grained isolation |
| **Dynamic** | Domains derived from shared-limit relationships | Accounts sharing a limit → same domain |

**Critical constraint**: Do NOT split a shared exposure limit into independent, uncoordinated authorities. If accounts A and B share a $100k portfolio limit, they MUST be in the same Guardian domain.

---

## 3. Logical Partitioning by Actual Shared Risk Dependencies

### Dependency Graph Construction

```python
def build_risk_domains(ledger: GuardianLedger) -> list[set[str]]:
    """Group accounts by actual shared exposure limits."""
    # Query portfolio memberships and limits
    rows = ledger._connect().execute(
        "SELECT a.id, a.portfolio_id, p.exposure_limit FROM accounts a JOIN portfolios p ON p.id=a.portfolio_id"
    ).fetchall()
    
    # Build adjacency: accounts sharing a portfolio are connected
    adjacency: dict[str, set[str]] = defaultdict(set)
    for account, portfolio, limit in rows:
        portfolio_accounts = [a for a, p, _ in rows if p == portfolio]
        for a1 in portfolio_accounts:
            for a2 in portfolio_accounts:
                if a1 != a2:
                    adjacency[a1].add(a2)
    
    # Connected components = risk domains
    visited = set()
    domains = []
    for account in adjacency:
        if account in visited:
            continue
        component = set()
        stack = [account]
        while stack:
            a = stack.pop()
            if a in visited:
                continue
            visited.add(a)
            component.add(a)
            stack.extend(adjacency[a] - visited)
        domains.append(component)
    return domains
```

### Domain Characteristics

| Domain Type | Typical Size | Shared Limits | Coordinator |
|-------------|--------------|---------------|-------------|
| Prop firm cohort | 5-20 | Firm-wide daily loss, max positions | Single Guardian |
| Strategy cohort | 3-15 | Strategy allocation limit | Single Guardian |
| Independent accounts | 1 | None (no shared limits) | Independent |
| Multi-firm portfolio | 10-50 | Cross-firm limits (rare) | Single Guardian |

**Key insight**: Partition by `portfolio_id` from `accounts` table — this is the ACTUAL shared limit boundary.

---

## 4. Guardian Partitioning Design (Logical Only)

### Option A: Single GuardianLedger, Logical Domains

```python
@dataclass(frozen=True, slots=True)
class GuardianDomain:
    accounts: frozenset[str]
    portfolio_ids: frozenset[str]
    shared_limits: frozenset[str]  # limit identifiers

class PartitionedGuardianLedger(GuardianLedger):
    """Wrapper adding logical domain awareness — NO new tables."""
    
    def __init__(self, ledger: GuardianLedger, domains: list[GuardianDomain]):
        self._ledger = ledger
        self._domains = domains
        self._account_domain = {a: d for d in domains for a in d.accounts}
    
    def domain_for(self, account: str) -> GuardianDomain:
        return self._account_domain.get(account, GuardianDomain(frozenset([account]), frozenset(), frozenset()))
    
    def admission_guard_domain(self, account, request, admission, at):
        """Scoped admission check: only domain members, not full portfolio."""
        domain = self.domain_for(account)
        # Check evidence only for domain accounts
        # Check portfolio uncertainty only for domain portfolios
```

### Option B: Independent Guardian State per Domain (Physical Tables)

**REJECTED** — violates "single canonical Guardian implementation" and "do not split shared exposure limit". Physical partitioning only for research.

---

## 5. Research Test Matrix

| Configuration | Test | Metrics |
|---------------|------|---------|
| **1×100** | Baseline | 100-account signal p95, admission rate, protective starvation |
| **2×50** | Split by firm | Independent progress of each 50-account group under maintenance |
| **4×25** | Split by strategy | Same as above, finer granularity |
| **10×10** | Maximum isolation | Minimum blast radius; measure cross-domain overhead |
| **Dynamic** | Auto-derive from limits | Verify domain construction matches actual dependencies |

### Test Scenarios

1. **Independent admission**: 10 accounts in domain A, 10 in domain B — admit wave in A while B under maintenance
2. **Shared portfolio within domain**: 5 accounts sharing limit — verify conservation
3. **Cross-domain protective**: Protective in domain A shouldn't block admission in domain B
4. **Domain rebalance**: Account moves between domains (limit change) — verify no orphan state

---

## 6. Expected Outcomes (Hypotheses)

| Configuration | 100-account Signal p95 | Admission Rate | Protective Starvation | Writer Occupancy |
|---------------|------------------------|----------------|----------------------|------------------|
| 1×100 (baseline) | >500ms | <99% | High | 459ms |
| 2×50 | ~250ms | ~99% | Medium | ~200ms |
| 4×25 | ~125ms | >99% | Low | ~100ms |
| 10×10 | ~50ms | >99% | Minimal | ~50ms |
| Dynamic | Variable | >99% | Low | Variable |

**Assumption**: Partitioning eliminates cross-domain invalidation cascades. Writer occupancy per domain ≈ (accounts in domain) × (single account commit time).

---

## 7. Implementation Constraints (Mandatory)

| Constraint | Compliance |
|------------|------------|
| Single canonical GuardianLedger | ✅ Wrapper only, no new tables |
| No split of shared exposure limit | ✅ Domains built from portfolio_id |
| SQLite offline reference retained | ✅ Same schema |
| No new production dependencies | ✅ stdlib only |
| Physical DB partitioning research-only | ✅ Not implemented |

---

## 8. Integration with Transaction Research (Task 5)

| Feature | Interaction |
|---------|-------------|
| Group commit | One group commit per domain (not cross-domain) |
| Scoped evidence checks | Only check evidence revisions within domain |
| Priority writer | One writer per domain OR single writer with domain-aware queue |
| Protective priority | Protective in domain A doesn't consume regular slots in domain B |

---

## 9. Next Steps

1. **Implement domain builder** (read-only analysis of accounts/portfolios)
2. **Add logical domain awareness to admission_guard** (scoped checks)
3. **Test 2×50 configuration** on existing benchmark harness
4. **Validate cross-domain independence** under maintenance load
5. **Measure actual vs hypothesized latency reduction**
6. **Document limitations**: Domain rebalance, dynamic limits, cross-domain protective coordination

**Decision gate**: Owner review before any production partition sizes approved. Current research configurations only.