# Phase 7.7 transaction and scheduler research

`CandidateLedger._write()` and `_write_batch()` each acquire a SQLite `BEGIN IMMEDIATE` and commit the operation's durable effects together. `PolicyLedger._commit_policy_batch()` already groups offers in one `_write_batch` call. The public `max_group_size` accepts a bound and forwards it, but the receiving body uses one transaction regardless. The controlled public API probe requested two and recorded one transaction for five shared offers. This is a verified discrepancy between the docstring and the code.

`PriorityGuardianWriter.reserve_wave()` supplies a scheduling point between accounts. `reserve_batch()` submits a collective job. A priority lane selects the next job, so it cannot interrupt a transaction in progress. Compare group durability and partial outcomes against the same admissions and maintenance schedule. Include preflight costs outside the write transaction and the longest writer hold. A SQLite savepoint does not release the outer writer lock.

Existing segmented maintenance commits a checkpoint, two exposure feeds and a Guardian observation as separate operations when all succeed. The opt-in complete publication experiment publishes these together using existing transactional authority. The earlier [matched publication report](../phase-07-7-publication/REPORT.md) observed longer waits and a different refusal mix. Keep both offers and maintenance unchanged when comparing publication timing.

Measure SQLite acquisition starting immediately before `BEGIN IMMEDIATE`, hold from its return through `COMMIT`, and the `COMMIT` call separately. Hold includes commit. Queue residence is a scheduler measure. Normal group probes compare commit slices with different preparation boundaries, so the measured differences do not establish a faster end-to-end admission design. Existing protection and uncertainty handling remain authoritative.

See [raw probes and outcome assertions](ROOT_CAUSE_REPORT.md) and the [latency breakdown](LATENCY_BREAKDOWN.md).
