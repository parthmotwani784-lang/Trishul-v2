# Revised PostgreSQL comparison: host disturbance plan

This is a proposed plan and bounded offline diagnostic, not a new controlled
timing run. A new run requires owner confirmation of both this plan and its
benchmark window. SQLite remains authoritative; Phase 7.7 remains open.

## Previous attempts and Defender investigation

The [20:09 attempt](interrupted-01/post-stop-review.json) and
[20:48 attempt](interrupted-02/post-stop-review.json), their process/host
telemetry, outputs and original checksums are retained. Both affected paired
cells are **non-qualifying for a strictly isolated timing claim**. Their
`done.json` files verify file integrity only; they do not establish isolation.
The original synthetic SQLite files are retained locally and as `.sqlite.gz`
here; decompress to the original filename to check the original checksum.
The [artifact manifest](SHA256SUMS.txt) covers the retained files.

In the first attempt, the host sample ending at 20:09:27 IST attributed five
CPU seconds to Defender over roughly 6.5 seconds; the main PostgreSQL server
reported ready at 20:09:32.573. In the second, the sample ending at 20:48:30
attributed 4.23 CPU seconds to Defender over roughly 6.4 seconds; the main
server reported ready at 20:48:35.327. Early PostgreSQL initialization
processes were present in both sample periods. The available evidence places
these spikes during the broad pre-ready setup interval; it does **not** identify
the files Defender accessed or prove that initialization caused the activity.
The old samples cannot precisely locate the offer windows, so neither cell is
reclassified as isolated merely because the server was not yet ready.

Two additional **non-isolated diagnostics** exercised the revised phase markers
and sampler. The first used one independent account; the second used five.
In both, sample intervals showing Defender activity overlapped cluster setup,
fixture preparation and both backend workload envelopes. For example, in the
second diagnostic cluster setup was 8.205 seconds, fixture setup 2.313 seconds,
and the PostgreSQL and SQLite workload envelopes were 0.939 and 0.514 seconds.
Those envelopes include more than request latency. The sampled intervals span
multiple seconds and can overlap more than one phase; they show correlation,
not individual file access or a causal explanation. Search indexing and VS Code
activity also appeared in some samples. Both diagnostics retained their full
results and classification; ordinary interference did not stop them. These
diagnostics are not acceptance or backend-performance evidence.
A third bounded one-account diagnostic exercised the final clock-anchor and
summary checks: it retained an integrity-complete, disturbed result without
requesting a stop. Its output is also retained as diagnostic evidence.
A fourth bounded, PostgreSQL-first singleton diagnostic also continued through
disturbance with matching inputs, but produced different decisions: PostgreSQL
committed and reconciled the original request, while SQLite refused it with
`admission_predecessor_changed` and reconciled it as absent. Proofs and
liabilities consequently differed. Both backends committed the maintenance
checkpoint; its recorded writer queue waits were about 143 ms for PostgreSQL
and 0.05 ms for SQLite. This is consistent with a publication-order race, but
the available stage timestamps do not prove the exact cause. It is not evidence
that either backend is faster. The adverse result remains in diagnostic-04.
A fifth one-account diagnostic exercised the later host monotonic-clock
anchors: its clock checks passed, the cell was classified disturbed without
stopping, and both offers were refused. The earlier diagnostics predate those
host-clock anchors. These five diagnostics ran from an evolving, uncommitted worktree based on
`aaabd73`; exact hashes of every intermediate script version were not captured.
They support the observed phase correlation, not a reproducible controlled
performance claim. The proposed comparison pins its eventual committed source.

## Proposed window and classification

Before execution, the owner confirms the revised plan and window. Independently
record local time, source/fixture and dependency identities, PostgreSQL hashes
and settings, available RAM/storage, CPU, physical disk and paging, and a
sanitized process inventory over at least 30 seconds. Known heavy HistData,
simulator, backtest, research or other competing jobs must be paused. Normal
Windows services, VS Code and the controlling agent may remain; record their
presence and never stop or reconfigure them automatically. In particular, do
not disable Defender or add exclusions. A quiet preflight is a sample, not a
guarantee that the entire host is isolated.
Do not start with a known competing heavy job or the unsafe resource conditions
defined below. Ordinary service activity or a screening threshold crossing is
recorded and does not itself prohibit the comparison; it prevents an unqualified
strict-isolation claim.

The per-cell sampler records CPU, paging, physical disk throughput and queue,
available memory/storage, separate client/server process counters, and names,
PIDs and sampled activity for foreign processes crossing screening thresholds.
It does not record their command lines or credentials. The current conservative
**classification thresholds**, not acceptance gates, flag a sample if any
foreign process uses at least 25% of one CPU core or 10 MiB/s of process I/O,
host page input reaches 100/s, physical disk traffic reaches 50 MiB/s, or
available RAM falls below 4 GiB. Host paging and disk include benchmark work;
process I/O can include cached traffic. A flag therefore means *observed
activity*, not proven external causation. Sampling itself adds unquantified
overhead and does not cover every instant.

The trial emits wall-clock and monotonic anchors for cluster setup, fixture
setup, each backend workload and subsequent audit. A backend workload envelope
includes preparation, admissions, protection and reconciliation. Each offer's
recorded monotonic arrival and terminal/commit timestamp remains the source for
request latency; setup is not added to offer-to-commit latency. Full payload
capture and audit occur outside individual offer latency but can affect the
broader envelope. Sample intervals are conservatively overlapped with each
phase and offer window. Because the nominal one-second sampler takes time to
query Windows, an observed interval may cover several seconds and overlap more
than one phase.

Each cell writes `host-classification.json`: setup, each backend's workload,
offer window and audit are separately marked `disturbed`,
`no_observed_disturbance` or `indeterminate`. A gap longer than five seconds
or missing coverage makes an interval indeterminate unless a disturbance was
observed. A wall/monotonic clock disagreement or clock-anchor sampling
uncertainty over 100 ms is indeterminate; smaller uncertainty is included
conservatively in the interval. Host samples also carry monotonic clock
anchors; missing, regressing or inconsistent host clocks prevent a clean
classification. An observed
setup disturbance is retained separately and does not automatically claim an
offer was disturbed or clean. `no_observed_disturbance` means only that the
sampled thresholds were not crossed during covered intervals; it is not proof
of strict isolation. A disturbed cell stays in the run and is never silently
replaced or omitted. The integrity checkpoint explicitly says `integrity-only`
and includes the classification and telemetry checksums; resume skips an
integrity-complete cell regardless of its host category.

The runner continues through ordinary and screened disturbances. It stops at
the next safe cell boundary if two consecutive samples show available RAM
below 1 GiB, free output-volume storage below 2 GiB, or available RAM below
2 GiB together with at least 2,000 page inputs per second. A sampler failure,
malfunction, mismatched original inputs, missing mandatory evidence, invalid
recovery or checksum/integrity failure also stops the run and retains the
attempt. The operator can request a boundary stop with `stop.requested`.
No foreign process is terminated by the runner or sampler.
If a cell exceeds the 300-second watchdog, the runner records a boundary-stop
request and waits for the in-flight cell rather than killing a potentially
uncertain transaction. A permanently stuck cell requires operator recovery;
the watchdog does not claim it can safely force a boundary.

The default serial comparison remains five cohorts per repetition, ten
repetitions, fresh synthetic stores and alternating backend order. Every offer,
eligibility decision, refusal, protection, proof, liability and recovery is
retained. Append-only summaries group each backend/cohort by its conservative
**workload-envelope** category; they include offered and eligible denominators,
eligible commits, complete waves, outcome/recovery counts, successful and
all-offer latency, protective claims, deadline misses and missing measurements.
Percentiles use nearest rank. Setup categories and offer-window categories
remain in each cell's classification file. Neither a screened group nor a full
mixed run is automatically called strictly isolated.

## Proposed command, after approval

After owner confirmation and the preflight above, use a **new** ignored output
directory and a nonempty host-evidence file without secrets. This command is
provided for review and has **not** been run as controlled timing:

```powershell
$py = 'C:/Users/motwa/Downloads/TradingProjects/TRISHUL-consolidated-offline/.venv/Scripts/python.exe'
$rev = (git rev-parse HEAD).Trim()
& $py -B scripts/run_p77_postgres_comparison.py `
  --fixture-root C:/Users/motwa/Downloads/TradingProjects/TRISHUL-V2/.foundation/p76-delivery `
  --bin .foundation/p77-postgres-offline/server/pgsql/bin `
  --driver .foundation/p77-postgres-offline/driver `
  --revision $rev --output .foundation/p77-postgres-offline/revised-comparison-window `
  --repetitions 10 --execute --window-confirmed `
  --host-evidence .foundation/p77-postgres-offline/revised-host-evidence.txt
```

Omit `--execute`, `--window-confirmed` and `--host-evidence` to print the plan
without starting a server. If a run stops, retain every attempt and summary;
reconfirm the window and host conditions before a later resume. A hard crash
can leave `runner.lock`: verify the recorded runner and its own trial cluster
are stopped before removing that stale lock. Remove `stop.requested` only after
the cause has been reviewed and the owner has confirmed the later window.
The original acceptance targets, uncontended singleton, 100-account, sustained
protection and physical-durability gates remain unqualified.
