# Serial SQLite and PostgreSQL comparison runner

**Superseded run instructions:** the former isolation-stop behavior and the
`--isolation-confirmed` command below are historical. Use the revised
[disturbance classification plan](../postgres-disturbance-evidence/REPORT.md)
after owner confirmation of that plan and a new window.

The runner `scripts/run_p77_postgres_comparison.py` plans five matched baseline
priority-writer cohorts per repetition: one independent account, five
independent, five shared, ten independent and ten shared. It runs paired
backends serially against a fresh synthetic SQLite store and a new PostgreSQL
cluster/schema for each cell. Backend order alternates by repetition. The
existing workload preserves and checks offer and protective payload digests,
prospective eligibility and maintenance payloads; it records original intent,
request digest, full synthetic admission/maintenance/protection inputs,
request/expiry timestamps, every outcome and recovery, proof
digests, duplicate replays, account/portfolio liabilities and protective
results. A refusal is retained; differing backend outcomes are not forced to
match. The source fixture, evidence timing and maintenance are those of the
matched synthetic workload, not an uncontrolled live feed.

Each attempt has its own directory. It retains the synthetic SQLite store,
PostgreSQL trial cluster, raw backend progress and final records, stderr,
server log, sampled client/server CPU, memory and I/O, and a
checksum checkpoint written only after input, denominator and recovery checks.
An interrupted or failed attempt is left intact; resume skips only verified
completed attempts and creates a new numbered attempt for incomplete or
tampered ones. A manifest pins clean source and P7.6 fixture revisions,
interpreter and SQLite versions, locked dependencies and lockfile hash,
driver tree and server executable hashes, Windows platform and power scheme.
Every invocation retains its supplied host-isolation evidence by hash. An
exclusive lock prevents concurrent runners. Create `stop.requested` in the
output directory to stop before the next cell; the current cell is allowed to
finish. If a hard crash leaves `runner.lock`, first verify that the recorded
runner and its own trial cluster are stopped, preserve all evidence, and then
remove only that stale lock before resuming. Repeat host-isolation checks and
obtain current owner authorization before resuming a later window.

The isolation flag and evidence file are operator attestations: the runner does
not independently determine whether the machine remains quiet throughout the
run. Monitor host CPU, memory, paging, disk, process activity and time during
the window; request a stop at a cell boundary if isolation is lost. Never stop
unrelated processes. Sampled process I/O is not necessarily physical disk I/O;
client-tree samples include setup and helper activity, and server process
working sets may share pages. This is a 1/5/10 baseline comparison, not the
100-account or sustained-protection qualification. Its singleton workload
includes maintenance and cannot alone qualify the uncontended 20 ms gate.
Full maintenance and protection payload capture occurs after the measured
offers; the broad wave-window metric includes that extra capture work.

SQLite uses DELETE journal and EXTRA synchronous mode. The trial PostgreSQL
adapter uses SERIALIZABLE transactions with fsync, synchronous commit and
full-page writes. SQL translation, abort behavior, storage types and pooled
connection semantics differ. The trial is not a production PostgreSQL
authority; an apparently faster result would require correctness review.

## Controlled-window command

Do not execute this command until the owner explicitly confirms a new isolated
window and the host has been independently checked. Record the checks in a
nonempty UTF-8 text file without credentials, and use a new ignored output
directory. The following assumes the documented disposable installation and
clean pinned fixture worktree:

```powershell
$py = 'C:/Users/motwa/Downloads/TradingProjects/TRISHUL-consolidated-offline/.venv/Scripts/python.exe'
$rev = (git rev-parse HEAD).Trim()
& $py -B scripts/run_p77_postgres_comparison.py `
  --fixture-root C:/Users/motwa/Downloads/TradingProjects/TRISHUL-V2/.foundation/p76-delivery `
  --bin .foundation/p77-postgres-offline/server/pgsql/bin `
  --driver .foundation/p77-postgres-offline/driver `
  --revision $rev --output .foundation/p77-postgres-offline/controlled-matched-v1 `
  --repetitions 10 --execute --isolation-confirmed `
  --isolation-evidence .foundation/p77-postgres-offline/host-isolation-evidence.txt
```

Omit `--execute`, `--isolation-confirmed` and `--isolation-evidence` to print a
50-cell plan without starting a server or timing. The executable command must
run with pinned Python 3.14.11 and the locked dependency environment; it
refuses dirty source/fixture trees or an existing server using the trial
executable. It copies the host evidence into the run directory. On resume use
the identical revision, fixture, output and repetitions with newly confirmed
isolation evidence. The runner rejects changes in its pinned environment.

## Validation

The retained [PostgreSQL-first](attempt-01/result.jsonl) and
[SQLite-first](attempt-02/result.jsonl) one-account cells were ordinary
non-isolated diagnostics. Their associated telemetry, logs, and `done.json`
checksums are retained alongside them. Those initial attempts used the earlier
checkpoint schema. Attempts 03 through 08 record intermediate versions. The
latest [PostgreSQL-first](attempt-09/result.jsonl) and
[SQLite-first](attempt-10/result.jsonl) cells retain the full synthetic
admission, maintenance and protection inputs and verify their digests. Their SQLite stores
are retained locally and as `.sqlite.gz` files here;
decompress to the corresponding `.sqlite` path to verify the original
`done.json` checksum.
A [checksum manifest](SHA256SUMS.txt) covers the retained diagnostic artifacts.
A separate five-shared PostgreSQL-first
diagnostic also preserved matching inputs and outcomes. These tests do not
measure backend superiority. Deterministic tests simulate a failed attempt,
resume without overwriting it, skip verified completed cells, retain tampered
evidence and create a new attempt, reject a changed deadline, retain a backend
refusal, and refuse execution without an isolation attestation.

The existing synthetic crash and recovery tests remain bounded. Physical power
loss, a network interruption during COMMIT, sustained protection and 100-account
qualification remain open. No controlled timing was run for this change.

Further serial, non-isolated runner checks exercised five shared, ten
independent, ten shared and five independent accounts in attempts 11 through
14. All four cells completed the current checksum, input and recovery checks.
The paired per-request outcomes, stored proof audits and liabilities matched in
these particular cells; that observation does not imply performance superiority
or equivalence for all schedules. Their raw outputs, telemetry, server logs and
compressed synthetic SQLite stores are retained with checksums here.

The full trial clusters and uncompressed SQLite files remain in local attempt
directories. Inspect logs for sensitive content before sharing them. The
intermediate combined test failure caused by a fixture missing the new
admission field is retained locally in .foundation/p77-postgres-offline/
pytest-runner-final-02.log; the corrected combined suite passed.
