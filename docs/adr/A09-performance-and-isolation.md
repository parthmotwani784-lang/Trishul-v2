# A09 — Performance measurement and resource isolation

**Status** DIRECTION APPROVED — 2026-12-11; detailed acceptance and implementation gates pending

**Revision** 0.1, 2026-12-11

**Decision owner** Project owner, with architecture, execution and operations review

## Context

D07/D15 and P1–P5. Legacy code has sequential polling, shared mutable state, I/O in handlers and separate cold workloads. No timings were recorded. [Pinned verification](../migration/12_phase_zero_verification.md)

## Proposed decision

- Isolate hot execution and risk from research, dashboard, scraping, analytics and compiler workloads with explicit CPU, I/O and queue budgets. Use bounded queues, expiry and backpressure and bounded concurrent account workers.
- Use monotonic stage timestamps with one trace identity and separately report cold start, decision, queue, risk transaction, submission, acknowledgement, fill and reconciliation. Record cross-account skew and recovery under stress.
- Use proposed account counts 1, 5, 8, 10, 25, 32, 50 and 100 and 0, 20 and 100 positions per account. Compare idle and cold-path-contended workloads. Publish measured baseline before setting objectives or selecting a store.
- Apply correctness checks first, including budget conservation, unique events, wrong-account denial and persistence of protective authority. Retain mandatory security and risk checks in every performance configuration.

## Alternatives considered

Unbounded worker queues are simple but obscure expiry and resource contention. Separate services or distributed coordination remain future options after measurement.

## Consequences and unresolved details

Isolation and instrumentation consume resources. Define worker/capacity policy after measured baseline. Cross-process clocks require correlation discipline.

## Acceptance and owner approval

Review the benchmark protocol, fixture digests and repeated runs. Require invariant checks and tiered latency reports before deciding on service objectives or infrastructure.

Direction approved by owner on 2026-12-11. Detailed policy, acceptance evidence and dependent phase authorization remain pending. This record proposes the contract and acceptance evidence. It grants no implementation or trading authorization.
