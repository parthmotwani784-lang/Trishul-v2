## 2026-12-19 — Prop Firm Simulator quality gates and integration corrections

The feature/prop-firm-simulator branch was updated on draft PR #26 to correct
the pipeline integration, replay efficiency, accounting separation, checkpoint
recovery, and static typing defects identified in review. The changes reuse the
consolidated main baseline modules without duplicating engines or weakening
existing tests.

### Integration corrections

- Orchestrator now wires Risk Authority sizing/reservations, Multi-Account
  Manager allocation, Account Guardian checks, and A24 LiveRuntime /
  DecisionEngine per account through the existing consolidated components.
- Lifecycle transitions, challenge outcomes, breach detection and payout
  eligibility are derived from actual simulated account state and reconciled
  execution evidence instead of hardcoded periods.
- Payout accounting separates nominal funded capital, realized and unrealized
  trading P&L, account equity and actual payout receipts; profit-split
  handling and duplicate-event prevention were corrected, and commissions or
  swaps are no longer deducted twice when already reflected in trading profits.
- Replay controller reuses ParquetFile readers across batches instead of
  decompressing row groups per tick, verifies manifest digests, handles
  corrupted partitions and schema failures explicitly, and never converts
  reader exceptions into successful end-of-data.
- Checkpoint restoration now preserves replay cursors, immutable dataset
  identities, account lifecycle, accounting events, pending work and random
  generator state, and uses stable deterministic digests instead of
  process-dependent Python hash seeds.

### Quality gates (local Windows, pinned project environment)

| Gate | Status | Notes |
|------|--------|-------|
| Simulator unit tests (103) | Passed | contracts 11, clock 18, lifecycle 16, accounting 10, faults 13, multi-account 14, orchestrator 13 + 8 V11 integration |
| Ruff (simulator + contracts) | Clean | src/trishul/simulator/, src/trishul/contracts/__init__.py |
| Mypy (simulator, 14 source files) | 0 errors | Previously 93; all simulator typing defects corrected without blanket ignores |
| Python 3.14.11 / locked deps | Preserved | Project .venv and uv.lock unchanged |
| Safety gates | Preserved | No weakening of core contracts; core modules unchanged |

### Outstanding limitations

- The seven pre-existing regression failures in the original TRISHUL test
  suite (test_installed.py, test_risk_authority.py, test_rule_evidence.py)
  relate to subprocess pytest isolation, not the simulator workstream.
- Full installed-wheel regression suite, frozen V11 suite and hosted
  Windows/Linux CI on the corrected head are recorded on PR #26 checks.
- Resource isolation is enforced by configurable bounded memory and open
  reader limits in SimulatorConfig; OS-level process isolation evidence
  remains outside this workstream.

### Next steps

1. Hosted Windows/Linux CI on PR #26 with Python 3.14.11.
2. Independent review of orchestrator wiring, accounting and recovery design.
3. No merge, live connectivity or production deployment.
