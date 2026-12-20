# Streaming readiness experiment

The benchmark-only `streaming` arm uses the existing readiness preparation
and priority writer. Each account prepares on a bounded worker pool. The
coordinator submits a ready independent account without waiting for unrelated
accounts. Within each portfolio it submits in original offer-index order.
Before first submission it checks the current prepared account and portfolio
mapping and refreshes a stale plan. The ledger and Guardian retain their
canonical final checks. Unknown outcomes fence later submissions. A Guardian
refusal is not retried.

The deterministic delayed-account test proved that an independent second
account commits while the first account remains blocked. In a shared portfolio
the second account waited for the first and its stale projection was rebuilt.
An injected discarded acknowledgement stopped the other offer and reopening
reconciled the original identity with exact liabilities.

The [diagnostic records](streaming-diagnostic.jsonl) contain two fresh trials
per arm and portfolio with five accounts. They were measured on a non-isolated
host with a dirty experimental harness. They are functional evidence and do
not qualify latency.

| Portfolio | Existing readiness | Streaming | Streaming plan consumption |
| --- | ---: | ---: | ---: |
| Independent | 8/10 | 10/10 | 10/10 |
| Shared | 10/10 | 10/10 | 9/10 |

In the shared streaming sample eight plans were refreshed before submission
and one submission performed canonical recalculation. The two original
readiness refusals in the independent sample were Guardian evidence changes.
The source data retain every original offer, timestamps, protective actions,
recovery and counters. These few trials do not establish a general improvement.

The current evidence justifies retaining baseline, scoped and streaming as
the candidates in the existing [controlled plan](READINESS_PROTOTYPE.md).
Replace `readiness` with `streaming` in that command. Review paired
original payloads, eligibility, release timing and every outcome before
comparing latency. Owner confirmation of a new isolated window remains
required. The 99%, 20 ms, 500 ms, sustained protection and recovery gates
remain open.
