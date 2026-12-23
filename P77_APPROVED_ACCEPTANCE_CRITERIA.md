# Phase 7.7 Approved Acceptance Criteria

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `cb42087`  
**Owner-Approved:** 2026-12-24  
**Architecture:** Candidate A — Single-host SQLite with rolling occupancy triggers

---

## Revision Rationale

The owner has approved Candidate A as the selected architecture and authorized
offline canonical integration, migration implementation, disposable-copy
rehearsal, and controlled qualification. The previous 20 ms / 99% and proposed
75 ms / 95% targets are superseded by the mandatory targets below.

TRISHUL is a multi-account, risk-controlled algorithmic trading system — not
an HFT platform. Financial safety and execution correctness take absolute
priority over latency.

---

## Mandatory Acceptance Targets (Non-Negotiable)

| Metric | Target |
|--------|--------|
| Single-account admission p95 | ≤ 50 ms |
| Single-account admission p99 | ≤ 150 ms |
| Eligible signal admission rate | ≥ 97% |
| Unauthorized execution | Zero |
| Duplicate execution outcomes | Zero |
| Cross-account state leakage | Zero |
| Occupancy cap violations | Zero |
| Protective deadline misses | Zero in qualification workloads |
| Known safety-critical regression failures | Zero |

---

## Multi-Account Working Qualification Targets

| Workload | p95 | p99 | Eligible admission |
|----------|-----|-----|-------------------|
| 1 account | ≤ 50 ms | ≤ 150 ms | ≥ 97% |
| 5 accounts | ≤ 100 ms | ≤ 200 ms | ≥ 97% |
| 10 accounts | ≤ 150 ms | ≤ 300 ms | ≥ 97% |

The 100-registered-account workload is reported separately, including selection
latency, account rotation, complete signal processing latency, and protection
coverage. 100 registered accounts ≠ 100 simultaneously occupied accounts.

---

## Admission Measurement

**Eligible admission rate formula:**

```
Eligible Signal Admission Rate =
  Durably Admitted Eligible Opportunities / Total Eligible Opportunities Submitted
```

### Signal Classification (Mutually Exclusive)

| Category | Included in Numerator | Included in Denominator | Notes |
|----------|----------------------|------------------------|-------|
| Successful admission | Yes | Yes | Signal durably admitted |
| Legitimate risk or policy denial | No | No | Guardian/Risk Authority denial |
| Independently established stale or expired input | No | No | Signal past validity |
| Legitimate capacity deferral | No | No | At occupancy cap; system functioning correctly |
| Infrastructure failure | No | Yes | System defect preventing eligible opportunity |
| Transaction contention | No | Yes | Concurrent access conflict |
| Internal race condition | No | Yes | System defect |
| Unknown outcome | No | Yes | Commit status ambiguous |
| Unexpected signal loss | No | Yes | Signal lost without legitimate reason |

**Infrastructure failures, internal races, contention-related losses, and
unexpected expiration caused by internal delays must count against eligible
admission when they prevent otherwise eligible opportunities from succeeding.**

Do not manipulate denominators to achieve 97%. Report both signal-level and
account-offer-level admission statistics. No silent signal losses are
acceptable.

---

## Latency Measurement

**Boundary:** From receipt at the canonical admission boundary through
acknowledged durable commit.

**Included:**
- Queue waiting
- Required eligibility checks
- Risk authorization
- Guardian checks
- Rolling occupancy enforcement
- Reservation
- Liability accounting
- Transaction commit

**Excluded:** Strategy computation, broker communication (reported separately)

**Clock:** Real monotonic elapsed time. Synthetic clocks may be used for
deterministic functional tests, not to manufacture latency results.

---

## Safety Requirements (Do Not Relax)

| # | Requirement |
|---|-------------|
| SN-1 | Account-specific drawdown enforcement |
| SN-2 | Risk Authority authorization on all admission paths |
| SN-3 | Guardian protective actions (final authority, cannot be bypassed) |
| SN-4 | Multi-account isolation (no cross-account state leakage) |
| SN-5 | Prop firm rule enforcement |
| SN-6 | Duplicate execution prevention (exactly-once durable state) |
| SN-7 | Durable reservation state (persistent across crashes/restarts) |
| SN-8 | Lost acknowledgement reconciliation (original request on reopen) |
| SN-9 | Crash and restart recovery (slot retained until reconciled) |
| SN-10 | Transaction consistency (atomic batch admission) |
| SN-11 | Commit uncertainty handling (`unknown` until reconciled) |
| SN-12 | Fail-closed behavior for uncertain financial state |

No known safety-critical defects are acceptable for production promotion.

---

## Stop Conditions

**If all mandatory gates pass:** Stop optimization, freeze Candidate A, defer
non-critical improvements, prepare for independent review and merge approval.

**If a mandatory gate fails:** Identify exact failing requirement, provide
measured evidence, perform focused correction where feasible. Do not weaken
safety requirements. Do not silently revise performance targets. Do not
continue indefinite experimentation.

---

## Production Gates (Separately Gated)

The following remain separately gated and are NOT part of this acceptance:

- Production deployment
- Active database migration on production data
- Broker connectivity (live or demo)
- Merge into main
