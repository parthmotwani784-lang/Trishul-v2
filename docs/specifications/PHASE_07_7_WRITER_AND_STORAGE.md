# P7.7 writer and SQLite trial

The existing bounded writer has separate regular and protective queues.
`reserve_wave` orders validated offers by portfolio and account and
submits one independent durable account transaction at a time. It
returns one outcome per original offer. Protection has priority
between transactions, with one waiting regular job scheduled after
at most eight consecutive protective jobs. It cannot preempt an active
SQLite transaction.
Concurrent wave offers receive explicit busy results. The accepted
collective batch remains available with its original atomic semantics.

If a started operation times out, the wave returns an unknown result
and blocks later waves. Reconciliation waits until the running operation
has finished, checks the original request and returns no executable
replay. A queued operation that expires before starting is a known
noncommit. Protective work can still use its reserved queue. The
rule bounds the number of intervening protective jobs, not elapsed
time. After the active job completes, a queued regular job with
q regular jobs ahead can have at most 8(q+1) protective jobs and q
other regular jobs scheduled before it. The regular queue admits at
most 128 waiting jobs. This count bound assumes each selected job
finishes and the queued job has not expired or been cancelled. A
previously admitted legacy collective batch can still occupy the
writer for its full transaction. Other callers can access the ledger
outside this writer, so the caller must preserve and reconcile unknown
requests across process restart.

## Preliminary storage comparison

The [raw observations](../research/PHASE_07_7_STORAGE_PRELIMINARY.jsonl)
and `scripts/trial_sqlite_journals.py` use copied synthetic Guardian
stores on Windows. Historical migration and other host work were active.
Three repetitions used five shared accounts, direct simultaneous
admission and synthetic maintenance. The normal ledger retained
DELETE journal and EXTRA synchronization. A disposable subclass
used WAL and FULL, with foreign keys enabled. This trial does not alter
the accepted ledger configuration or select a production backend.

DELETE all-terminal wave times were 585.800, 513.303 and 549.165 ms.
WAL times were 478.558, 503.593 and 459.168 ms. The DELETE waves
committed four accounts each and one wave included a busy outcome.
WAL committed four, three and four accounts, with one busy outcome
in the second wave. The remaining outcomes were Guardian denials. These small, correlated
non-isolated samples do not establish a performance ranking.

For each store, a deliberately lost admission commit acknowledgement
returned unknown and durable lookup returned a replay without an
executable intent. A subprocess exited during an uncommitted auxiliary
probe and after committing a second probe. Reopening found only the
committed probe. Integrity checks, backup copies, reservation counts
and liability checks passed. WAL checkpoint TRUNCATE returned
`(0, 0, 0)` after the workload. Database sizes ranged from 684,032
to 700,416 bytes. The crash probe tests SQLite transaction recovery
alongside a populated synthetic ledger. It does not simulate an
abrupt process termination at every admission instruction or power
loss. Timed SQLite COMMIT calls ranged from 3.336 to 41.713 ms in
DELETE and 0.043 to 9.480 ms in WAL. The measurements include
commits of read-only refusals and instrumented execution overhead.
They do not isolate filesystem sync latency or physical durability.

## Projection and recovery

`scripts/profile_account_projection.py` profiles five independent
synthetic accounts. Under non-isolated host load, 15 replayed Guardian
events had an 8.474 ms median with an unchanged, revalidated
projection. A subsequent 15-event forced-rebuild sample had a
15.582 ms median. Both timings include the durable replay operation.
The samples are sequential and profiled, so the difference is not an
isolated service guarantee. The optimization retains the projection
only when the durable operation reports replay and current scoped
versions and Guardian lineage still match. Otherwise it rebuilds.
New evidence continues through the incremental durable checkpoint and
a full derived projection refresh.

The Guardian checkpoint harness replayed 50,003 synthetic events in
49 batches with four reopens. It matched the full evaluator, retained
the kill latch and required a reviewed reset. The recorded run took
168.378 s for the rebuild and 3.517 s for the separate oracle. Host
contention applies. Run `python -B scripts/verify_checkpoint_history.py
--guardian --events 50003` in the locked offline environment.

The illustrative 500 ms protection claim target and the P7.7
performance gate remain open pending isolated sustained-load testing.


## Sustained protective fixture

Three non-isolated fixture repetitions queued ten independently
authorized protective actions while an independent admission wave
was active. In each run, a waiting admission executed after eight
protective jobs and before the remaining two. All 30 protective
actions applied one fake effect and reconciled. All six admissions
committed. The regular queue times ranged up to 613.722 ms and
protective claim p95/max were 957.715/994.030 ms across 30 actions.
Thirteen claims exceeded the illustrative 500 ms target. The first
action was deliberately held until the regular job was queued, while
the acceptance suite and historical work were also running. This is
a scheduling fixture under host contention, not a continuous-arrival
capacity estimate or a wall-time guarantee.

Prepared direct and batch admission now report an existing persistent
policy hold when preflight is invalidated. This check uses the same
ledger transaction after the Guardian veto and does not run a full
evaluation or create an intent. Synthetic parity tests cover reviewed
revocation, missing operational evidence, prohibited news and an
unhealthy mandatory watcher across warm/cold and direct/batch paths.

Portfolio ordering now reads up to 100 account mappings with one
parameterized SQL query from one read transaction, preserving input
order, duplicate keys and missing-account results. A non-isolated
synthetic SQLite microbenchmark ran 200 iterations in each of three
repetitions. Individual-lookup medians were 0.938, 0.561 and 0.904 ms.
Batched-lookup medians were 0.612, 0.391 and 0.634 ms. Each result
matched exactly. The measurement covers lookup only and does not
establish an end-to-end latency gain.
