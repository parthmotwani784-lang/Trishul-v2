# Phase 7 offline Account Guardian

The Guardian is an independent logical state machine for each offline
account. It consumes scoped synthetic operational evidence and vetoes
new exposure in the existing ledger transaction. It uses the same
incremental account checkpoints, firm rules and approved manual,
automatic and hybrid policy projections as Phase 6.6B. Phase 7 adds
no broker connection, external execution adapter or dependency.

## Scoped evidence and transitions

An approved Guardian policy binds the account enrollment and previous
policy digest, sets a maximum evidence age, minimum available margin
and drawdown buffer, and enumerates separately permitted cancel and
reduce actions. An empty action list means hold only. Broker/server,
environment, account, session and fencing token must match the verified
lease and enrollment. The observation source is the existing scoped
synthetic checkpoint authority. Each observation has a monotone
session sequence, predecessor digest, observation and receipt times,
checkpoint, both independent exposure digests, connection status,
available margin and per-instrument bid/ask evidence. Duplicate input
is inert. Conflicting or gapped input persists a hold and retains the
last verified predecessor. Evidence values stay exact.

The existing checkpoint computes static and trailing daily/overall
drawdown, fees, cash flows, floating P&L and high-water marks. Its exact
next reset boundary bounds Guardian evidence validity. Phase 7 reads
that checkpoint, distinguishes provider breach from an internal
drawdown buffer or policy hold, and keeps checkpoint latches intact.
Missing connection, equity, exposure, margin, quote or mandatory
policy evidence fails closed. An initial verified observation can
establish healthy state. Subsequent faults, policy/configuration
changes and a new session require fresh evidence and reviewed reset.
Order-specific mandatory rules, including news cutoffs and strategy
eligibility, remain independently evaluated by Risk Authority on the
normal admission path.

```mermaid
stateDiagram-v2
    [*] --> healthy: first verified observation
    [*] --> kill: reviewed cold-start kill
    [*] --> hold: insufficient evidence
    healthy --> hold: stale data, conflict, buffer or policy hold
    healthy --> breach: provider drawdown breach
    healthy --> kill: reviewed operator kill
    hold --> kill: reviewed operator kill
    breach --> kill: reviewed operator kill
    hold --> recovery: fresh and complete evidence
    breach --> recovery: existing checkpoint reset and fresh evidence
    recovery --> hold: evidence unavailable
    recovery --> healthy: independent scoped reset
    kill --> healthy: fresh evidence and independent scoped reset
```

Healthy evidence can expire while no updates arrive. The admission
veto uses current time on every attempt. The offline scheduler also
accepts explicit deadline work to persist expiry as a state revision.
A kill can be recorded before the first observation on a configured
account. A new fence denies old-session events and retains existing
latches. Recovery requires a fresh observation later than the latch
and a separately reviewed control bound to the latest state digest.
Neither reconnect, process restart nor checkpoint rebuild grants new
authority. Guardian policy and state revisions, review subjects,
observations and protective transitions are retained in the ledger.
Clock and current evidence are injected, and the scheduler has no
ambient monitoring loop.

## Transaction and availability boundaries

The version 6 ledger checks the current Guardian in its shared reserve
implementation. Legacy managed APIs cannot bypass it. The transaction
validates the account, session, quote price and age, margin, evidence
digests, drawdown room after exact internal and independent liabilities,
and shared portfolio health and uncertainty. Every member of the
affected portfolio must have current verified shared observations.
A local margin/quote hold or deliberate kill only vetoes its own
account when shared exposure evidence remains current. Unresolved
broker or protective effects block the affected portfolio. Ordinary
SQLite lock contention returns a known busy result without inventing
a breach or clearing an existing hold.

The reservation, intent, outbox, original admission proof, Guardian
state proof and exact balances are written in the same transaction.
The direct path checks the Guardian deadline at the write boundary
including after storage mutations. The batch checks each included
Guardian proof again before the shared commit and rolls back on
expiry. A replay inspects the stored outcome and carries no dispatch
authority. A database COMMIT failure remains uncertain and requires
lookup with the original request.

## Independent protective authority

A protective request binds the exact existing position or accepted
pending order, account, session/fence, side, quantity, reviewed action
policy and independent pair. A reduce request cannot cross zero or
reverse the position. A cancel requires a matching observed broker
order identifier and unsettled ledger liability. An unacknowledged
internal-only reservation does not qualify. The configured operation
also requires an independent subject-specific review. A stale normal
strategy, its approval or an account kill does not authorize or block
a separately verified protective action.

The protective outbox records one durable intent for each scoped
idempotency key and one active operation per exact target. Work
progresses from queued to claimed, then applied, partial, unknown or
expired before execution. The claim is durable before the fake adapter
is invoked. The second transaction rechecks the active lease, original
pair, target and expiry. Only the in-memory fixture adapter is accepted.
It deduplicates by intent digest and models exact, partial and dropped
acknowledgements. A crash after the claim, or a lost result after
execution, requires reconciliation. The same key is never offered
again. The fake receipt never releases ledger cash. Cancel release
requires the existing independent broker-report path, and reduction
or cancellation requires a fresh pair and a separately reviewed
resolution. The protective path can set a Guardian hold, which has
its own explicit reset.

The offline scheduler uses bounded concurrent monitor workers and a
separate single protective worker with a reserved queue. It limits
pending work to one item per account and lane and returns known queue
refusal or uncertainty after a started timeout. Protective scheduling
has independent capacity. Both paths still share SQLite and its write
lock, so priority cannot preempt a transaction already holding it.
No real dispatch adapter, handlers or credentials are present.

## Threat model and verification

| Fault | Control and evidence |
| --- | --- |
| Old fence, cross-account evidence or wrong quote price | Scoped lease, evidence and quote checks at write; reconnect and stale tests |
| Kill races with prepared risk proof | Current Guardian checked by the common transaction; kill interposition test |
| Exact deadline occurs during writes or batch | Rollback leaves no reservation, proof or cash mutation |
| Stale, duplicate, gapped or conflicting evidence | Durable reason and predecessor; stale, gap, age, margin and exposure regressions |
| Floating loss or reset transition | Checkpoint oracle, daily/overall static/trailing and DST regressions, plus Guardian floating and exact buffer tests |
| Peer connection failure | Scope only the affected portfolio; independent account remains eligible |
| Partial, unknown or ambiguous protective result | Reviewed fresh pair plus durable exact action key; no re-offer after lost acknowledgement or storage uncertainty |
| Wrong protection side, quantity or unacknowledged cancel | Independent pair, recorded broker order identity, exact quantity and reviewed action allowlist |
| Worker stalls during monitoring | Protective queue can still run; started monitor result is uncertain |
| Restart during long history processing | Bounded stored checkpoint cursor, independent full recomputation and preserved Guardian kill |

Canonical examples and the generated JSON Schema are checked from the
installed wheel by the existing offline acceptance entry point.
[Guardian schema](../../schemas/guardian/v1/guardian.schema.json)
[Canonical examples](../../tests/fixtures/guardian/v1/examples.json)

## Migration, recovery and gates

Quiesce the v5 candidate, verify a read-only backup and run
`enable_guardian` against an authorized copy. The additive version 6
schema preserves profiles, enrollments, policies, market-data references,
reservations, outbox and checkpoint history. New risk in v6 fails closed
until each affected account has a reviewed configuration and current
evidence. Legacy v5 fixtures remain available only for replaying the
earlier candidate behavior in tests and benchmarks. An older executable
cannot adopt the version 6 writable file.

For recovery, verify persisted leases, liabilities, state history,
outbox and any claimed or unknown protective intent before considering
an explicit reset. Rebuild checkpoint history in reviewed batches using
the existing cursor API. A rollback requires a reviewed migration or
replay of state created after upgrading. The pre-upgrade backup cannot
safely replace a candidate that acquired newer latches, reservations,
intents or unknown outcomes.

Production authentication/signing, validated external data and broker
identity, operating-system recovery and power-loss assurance remain
separate. No production latency or dispatch claim follows from the
offline test. The pre-Phase-8 performance gate stays open. Phase 7.5
parallel preflight, optimized atomic batch comparison, and equivalent
integrated PostgreSQL testing require new owner authorization.



## Synthetic benchmark

The [raw measurements](../research/PHASE_07_GUARDIAN_BENCHMARK.jsonl)
contain every observed outcome, wall-clock spans, timing samples and
the long-history recovery result. Run the pinned toolchain with
`python -s -B scripts/benchmark_guardian.py --revision <tested-source-id>
--repetitions 2` using the installed Guardian wheel or its source on
`PYTHONPATH`. Run
`python -s -B scripts/verify_checkpoint_history.py --guardian` for the
standalone recovery case. The tested application tree was
`80b5d6c04cb7e1834db48c0b2efc4a2560a381f9`. Benchmarks ran with
CPython 3.14.11, SQLite 3.55.0 and the existing DELETE journal/EXTRA
synchronization settings on Windows 11 build 26300, Intel i5-9300H
with four physical and eight logical cores. Local acceptance and
recovery checks overlapped in the same host environment.

The 12 tested cells each used two fresh copies of a quiesced synthetic
database. The zero-position sweep included 1, 5, 8, 10, 25, 32, 50 and
100 accounts, with selected shared and independent portfolios.
Additional cells used 100 positions at 1 independent and 5 shared,
and 20 positions at 10 shared and 25 independent accounts. Monitoring
offered one simultaneous event per account and used at most eight
workers. The next wave offered all account admissions at a common
barrier, plus an independent fake reduction where positions were
available. Concurrent protection caused legitimate account or shared
portfolio vetoes. The timed spans exclude fixture setup and read-only
reopen verification. The full portfolio/position/operating-system
cross-product and simultaneous changes from the full set of upstream
feeds remain unmeasured. This workload has only two independent
signals per cell and cannot establish robust p95 or p99 signal
estimates. Quantiles below use nearest rank.

| Metric | Guardian updates | Admissions and protection |
| --- | ---: | ---: |
| Offered / committed | 544 / 393 | 552 / 133 |
| All outcomes p50 / p95 / p99 / max (ms) | 601.308 / 2,008.079 / 2,217.870 / 2,301.810 | 2,366.465 / 4,463.615 / 4,598.185 / 4,765.500 |
| Committed p50 / p95 / p99 / max (ms) | 520.467 / 1,968.487 / 2,254.022 / 2,301.810 | 1,176.264 / 4,463.615 / 4,718.859 / 4,765.500 |
| Offered / committed per timed second | 28.18 / 20.36 | 14.65 / 3.53 |
| Launcher queue p95 (ms) | 86.520 | 250.966 |
| SQLite lock wait / write hold / COMMIT p95 (ms) | 379.487 / 51.084 / 17.292 | 689.949 / 371.756 / 131.029 |
| Process CPU (seconds) | 17.03 | 52.30 |
| Peak DB / sampled journal / sampled process RSS (bytes) | 5,169,152 / 66,176 / 122,978,304 | 5,259,264 / 74,384 / 163,495,936 |

Queue timing measures the launching thread's wait at the common
barrier. Worker transactions include scheduler activity, with
transaction start/end and SQLite lock and COMMIT spans recorded
separately. COMMIT includes configured sync. Independent stages can
overlap across tasks and disk sync latency was not isolated. Reopen
and state/financial proof checks took a median 175.536 ms and a
maximum 1,500.181 ms. Every repetition checked for conservation of
ledger balances and one Guardian proof per new reservation.

The 544 admissions produced 126 reservations, 386 known
write-contention refusals and 32 protective-state denials. Seven of
eight fake reductions returned applied and one returned uncertainty
requiring lookup with its original intent. The benchmark did not
retry uncertain operations. In the 100-account shared cell, 128 of
200 monitor writes and 14 of 200 admissions committed. The two
complete admission-outcome waves ended after 4,598.902 ms and
4,950.746 ms, including refused requests. Neither wave committed
all its admissions. These results leave contention and performance
acceptance open.

The version 6 test rebuilt 50,003 events in 49 batches capped at 1,024
events, with four reopens. Durable recovery took 261.362 seconds and
the independent in-memory comparison took 8.500 seconds. The verified
result matched, the original kill latch survived and the separate
checkpoint reset stayed required.
