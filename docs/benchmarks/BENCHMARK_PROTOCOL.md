# Proposed benchmark protocol

**Status** Proposal for A01/A02/A07/A09 review. No benchmark executed during Phase 0.5. Approved scope determines which workloads may run. Start with an offline fake broker, synthetic accounts and lawfully approved replay fixtures. Demo/canary or live timings require their own authorization and reporting series. [Performance audit](../migration/07_performance_review.md) · [A09](../adr/A09-performance-and-isolation.md)

## Fixture and environment manifest

Record run ID and UTC time, source and dependency lock digests, CPU/RAM/storage and OS, interpreter, process/worker and core limits, power mode, storage candidate, transactional durability/cache settings, logging mode, adapter and engine, dataset digest, metadata rules and deterministic seed. Record ownership/rights for every dataset and fixture input. Identical input manifests drive candidate comparison.

Use pinned UTC synthetic quotes/events and explicit instrument tick, point, lot and money conventions. Include FX/JPY and XAUUSD variants, partial fills and known correct ledger state. Define account/portfolio budgets independently and mix same-symbol and different-symbol orders. Fake terminal latency distributions and failures are declared parameters. They never represent measured broker latency. Compare executors only for matching strategy revisions, clocks, fills and cost policies.

## Workload grid and procedure

- Proposed account counts **1, 5, 8, 10, 25, 32, 50, 100** and positions per account **0, 20, 100**. Where a workload scales by account exposure, run the 24 account/position combinations. Preserve P1 audit points 1/8/32 and the roadmap points in the same manifest. Separate startup, in-process runtime and simulated adapter delay.
- At each grid cell run steady traffic and a deterministic synchronized burst. Compare idle and controlled research/monitoring contention. Publish event rates, burst sizes and queue/worker limits in the fixture manifest. Use the same limits across comparable candidates unless testing the limits themselves.
- Warm and seed each run, discard a fixed, recorded warmup window, and run at least five independent measured repetitions for baseline comparison, subject to approved workload size. Repeat with a fresh process/store for cold-start cases. Reset fixtures between runs and record iterations, post-warmup samples, errors and exhaustion.
- Replay wrong identity, expired quote, lease fence, stale rule/latch snapshots, duplicate deal, disconnect, unknown ACK, feed lag, partial fills, full queues, slow consumers and process crash around commit/replay. Report these scenarios individually rather than weighting them invisibly into a nominal distribution.
- Use a virtual clock for deterministic semantics and a monotonic wall clock for measured timings. Record timestamps at decision start/end, reservation queue/transaction, adapter queue and transmit, ACK, first/last fill, durable reconciliation and recovery. Aggregate cross-process spans only with a defined host timebase or timestamp correlation procedure.

| Series | Setup | Required invariant and metrics |
|---|---|---|
| P1 Decision and reservation | Run same-account and cross-account tasks against clipped and saturated caps. Vary read mix, writer pressure, standalone versus shared endpoints, state age and transaction durability candidate. | Zero accepts above eligible headroom. Check rollback leaves no orphan and replay is identical. Report compute, commit wait, transaction time, contention retries, throughput and account-level tail. |
| P2 Fan-out, identity and restore | Schedule quote-aligned synthetic intents to isolated fake workers. Inject stale worker, disconnected account, wrong identity, partial fill, lost reply and reconnect. | Only account-affine sends, no automatic repeat on ambiguous ACK, no cross-account spillover. Report dispatch skew, cold connect and replay/recovery duration. |
| P3 Reconciliation | Replay duplicate, reordered and overlapping-window broker events during persistence failures and slow telemetry consumption. Include multiple distinct closes from one parent order. | Unique applied deal identities and known exact cash, P&L, exposure and kill state. Report event lag, backlog, durable commit, rebuild time and I/O. |
| P4 Research adapters | Freeze data, split windows, strategy identity, exact params, costs and expected order/fill trace. Compare eligible Trishul/ROLEX references and later LEAN/Nautilus adapters only after provenance/build authorization. | Report trace parity and any permitted price rounding. Record bars/sec, wall/CPU, RSS, storage and fixture load time. A mapping, causality or unsupported fill mismatch disqualifies the comparison. |
| P5 Contention and overload | Run candidate queues with controlled research I/O, subscribers and CPU work. Saturate the hot queue and then remove load; isolate protective path tests. | No risk/identity guard bypass, bounded queue growth and no blocked protective capability from cold traffic. Report queue percentiles, overflow reason counts, stale rejects, CPU/RSS and time to recover. |

## Metrics and review

Report stage p50/p95/p99/max with the quantile computation specified, sample counts and run-to-run variability. Show throughput, queue depth/wait, deadline misses, rejection categories, first-to-last submission/fill skew, modeled slippage versus fixture reference price, reservation/ACK failures and recovery time. Keep rejected, timed-out and incomplete requests in outcome counts and present their due times separately. Use compact telemetry with synthetic correlation keys.

Evaluate correctness before performance. The run stops or flags a hard failure for any over-reservation, duplicate applied deal, cross-account submission, unsafe reuse of ambiguous ACK, skipped mandatory denial or audit-state mismatch. Retain fail-case evidence with trace IDs. Compare storage choices only after proving semantic parity and agreed durability on the same setup.

Store by run manifest and raw result digests, and publish a reproducible summary with commands, exit status, hypotheses, deviations and scope. Baselines establish service objectives for owner review. There are no inferred performance targets or broker claims in this document.
