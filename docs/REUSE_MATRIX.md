# TRISHUL V2 — Prop Firm Simulator Reuse Matrix

**Generated**: 2026-12-18  
**Source**: Consolidated Integration PR #25 (merged at `f0458848`)  
**Target**: `feature/prop-firm-simulator` branch

## Current integration

| Capability | Canonical owner | Simulator use and evidence |
|---|---|---|
| Historical quote storage | Data Factory, DatasetStore, PyArrow | Manifest checksum and partition identity checks at discovery. Parquet checksum, schema and row count at first consumption. Receipt-time merge opens only due partitions and skips the completed prefix on restart. |
| Completed bars | Data Factory closed_bars and BRAHMA | Frozen V11 receives completed causal M1 bars. The E2E fixture verifies OHLC, quote volume and bid/ask execution semantics. |
| Strategy and feature evaluation | Strategy Registry, Shared Feature Factory, frozen V11, A24 LiveRuntime | Approved strategy bindings run on the common bar journal. A24 restores original position ownership. |
| Admission and drawdown | Multi-Account Manager, Decision Engine, Firm Intelligence, Risk Authority, Guardian | Approved profiles and published equity use canonical admission and drawdown checkpoints. Synthetic accounts produce different outcomes from common quotes. |
| Protected fills and reductions | SHIVA, Guardian and canonical A24 reconciliation | Nominal and same-price partial fills, reviewed protective exits, original-witness lookup for a lost acknowledgement. Only committed reconciliation drives P&L. |
| Settlement | Simulator PayoutAccountant and report contracts | Matched entry and reduction evidence determines realized P&L. Reviewed fixed and per-lot round-trip commission settles once per reconciled close. Restored commissions and P&L are checked against the durable effects. |
| Recovery | A24 journal, Guardian and SHIVA durable stores | Explicit checkpoint requires matching stores. Replay cursor and recent equity state are compact. The process-restart regression verifies cash flow, equity and lifecycle parity. |
| Firm-rule provenance | Firm Intelligence, policy store and RulesWatcher | Replay consumes approved provisioned rule and risk evidence. The fixture does not discover policies or promote published revisions. |
| Notification and dashboard | Existing offline notification and dashboard contracts | Existing interfaces remain available to their owners. Delivery and dashboard integration are outside this replay proof. |

## Remaining review gates

- The independent HistData audit has not been supplied to this workstream.
  Historical sample compatibility and research/runtime parity on that
  sample remain open. The archive was not opened for this task.
- ScenarioBroker wraps the in-memory simulation adapter. A24 protected
  entries instead use the durable SHIVA bracket store. Protected
  rejection, delayed acknowledgement, slippage, swaps, general fault
  injection and mixed-price partial cost basis need an approved evidence
  path through that store and reconciliation.
- The synthetic one-step challenge proof covers pass, failure and
  account-specific drawdown. Multi-phase progression, funded activation,
  payout and scaling require stage-specific approved policy evidence,
  session and risk rebinding, and lifecycle tests.
- Existing authoritative stores can advance between a market quote and
  the next simulator checkpoint. A24 restores witness ownership, while
  the simulator currently lacks a durable attribution from those
  effects to a replay cursor and settlement phase. Store mismatch
  remains a fail-closed recovery gate.
- The replay cap bounds open readers and decoded batch rows, and the
  equity reporter retains a rolling digest plus a 64-point tail.
  A24 feature and execution journals retain their existing capacity
  limits. Their scan cost and native decoder memory on the audited
  historical corpus require a separate measurement window.
