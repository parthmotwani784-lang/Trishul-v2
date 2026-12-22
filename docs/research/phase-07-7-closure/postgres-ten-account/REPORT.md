# Ten-account PostgreSQL Guardian correctness probes

These are non-isolated synthetic diagnostics on the draft PR after `8d00011`;
they do not qualify performance. The existing pinned P7.6 fixture supplies the
same original offer payloads, prospective eligibility, one-millisecond
maintenance arrival and two protective inputs to each backend. Each paired
run starts from a copied SQLite fixture and a PostgreSQL schema migrated from
that fixture. Both use the current coordinated priority writer; this is not a
comparison against the incremental arm. PostgreSQL uses SERIALIZABLE,
fsync, synchronous commit and full-page writes on the local disposable cluster;
SQLite uses DELETE/EXTRA. Isolation, lock behavior, aborts, data types and
connection pooling differ, so equal observed results do not prove equivalence.

For each of four attempts, the ten independent cohort produced nine committed
and one `guardian_evidence_changed` offer on each backend. The ten shared
cohort produced eight committed, one `reconciliation_pending` and one
`guardian_evidence_changed` on each backend. Per-original statuses and reasons
matched in these samples. Across the audited attempts 02-04, policy admission
payload hashes, Guardian state and expiry proofs, duplicate replay outcomes,
and exact account and portfolio liabilities matched by original identity.
Every committed original reconciled as replayed; denials reconciled as absent.
Both protective actions in each wave applied and reconciled on both backends.
Busy outcomes remain reported and were not treated as authorized admissions.

The audit is restricted to the synthetic outcomes reached in these samples;
it is not exhaustive proof under all concurrency schedules. Outcomes were not
forced to agree. A backend difference in a future run is evidence to investigate,
not grounds to drop a row or replay a refused request.

Separate-client tests exit immediately before Guardian COMMIT and immediately
after COMMIT returns, without sending the application result. The parent
reconciled the original identity as absent and replayed respectively; the
committed duplicate did not dispatch again, and liabilities reconciled. A
separate discarded-acknowledgement test exercised the ledger's unknown result.
The first crash-test attempt failed before the commit hook due to strict JSON
validation of tuple fields; using JSON-mode contract validation fixed the
fixture reconstruction. It remains in the local trial logs. Server crash tests
from the preceding study remain distinct. These tests do not simulate hardware
power loss or actual network partition during the server's COMMIT processing.

The [attempt 04 output](matched-ten-04.jsonl) includes per-request proof and
liability snapshots. [Attempt 04 process telemetry](matched-ten-04-telemetry.jsonl)
samples the trial client process tree and PostgreSQL server processes once per
second. Observed first-to-last CPU deltas summed by sampled PID were 11.34 s
client tree and 2.64 s server; observed read/write byte deltas were 118,198,430 /
34,553,926 for the client tree and 6,066,008 / 27,200,695 for the server.
Maximum single-process working sets were 100,069,376 and 50,966,528 bytes.
The client tree includes transient helpers and both backends; PID lifetimes
can begin or end between samples. These are lower-bound sampled process
counters, not attributable physical disk I/O, aggregate peak memory or
controlled benchmark measurements. Shared pages may be counted repeatedly.

Attempt 01 used the original runner; attempt 02 added audits but its telemetry
launcher was blocked by the host PowerShell execution policy. Attempt 03's
monitor tracked the virtual-environment launcher rather than its interpreter;
the monitor was corrected to include descendants for attempt 04. All raw
attempts and the incomplete telemetry are retained in this directory. The
corresponding local scratch directories include server logs and stderr. No
cluster remained running after the trial.

## Next comparison

Prepare fresh, serial, paired SQLite and PostgreSQL stores for each independent
and shared 1/5/10 cohort, with original offers, deadlines, eligibility,
maintenance and protection inputs pinned and every outcome retained. Record
clean source, fixture, lock and server hashes, isolation/durability settings,
separate client/server resource series, proof and exact liability checks,
duplicate and unknown recovery, and protective deadline misses. Compare the
same baseline writer first; include an incremental reference only after an
equivalent PostgreSQL path is validated. Repetitions, output manifests,
resumable cells and host isolation checks still need integration into a
controlled runner: the current one-wave diagnostic command is not a ready
performance qualification. Obtain a new explicit owner-confirmed isolated
window before controlled timing. The 100-account, sustained-protection,
durability and Phase 7.7 acceptance gates remain open.

## Runner follow-up

The subsequent serial runner supplies repetitions, balanced backend order,
telemetry, checksums and resumable attempts. See the [runner report](../postgres-runner-validation/REPORT.md).
Controlled timing still requires a new owner-confirmed isolated window.
