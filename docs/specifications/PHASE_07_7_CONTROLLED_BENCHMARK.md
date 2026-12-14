# P7.7 controlled benchmark plan

The prepared matrix uses a common harness and the same synthetic fixture
code for both revisions. The P7.6 source and fixtures are pinned to
`e3514c79cfa668af520a775876745d43460fc594`. The P7.7 source must be a
clean, explicitly supplied commit. The runner checks the Python and
locked dependency versions, source and fixture commits, clean worktrees,
and hashes of the matrix, cell runner and shared workload driver.
Both revisions use the same host, interpreter, policy settings, fixture
inputs and measurement harness.

The full factorial matrix has eight account counts, three position
counts, shared and independent portfolios, normal and burst traffic,
four policy modes and DELETE/EXTRA or WAL/FULL. Both revisions run in
each combination. That yields 1,536 cells. Every cell has three copied
fixture repetitions and four waves per repetition. A further eight cells
cover four representative configurations for both revisions, with five
repetitions and 20 waves each. The complete suite contains 1,544 cells,
4,648 fixture repetitions, 19,232 waves and 582,424 primary-account
offers. Each 100-account factorial cell supplies 1,200 account offers.

Two additional synthetic accounts in independent portfolios each carry
one protective fixture position. They are separate from the primary
account count and its position count. Both protective actions are
offered concurrently in the first wave of each repetition, including
zero-position cells. They are queued and reconciled using the same
reviewed offline protection APIs for both revisions. A separate
sustained 10-action test covers repeated protective scheduling. Equity,
exposure and Guardian updates repeat while each signal is active,
subject to a recorded 1,000-update or 60-second bound. A limit hit is
recorded and requires interpretation of that cell.

P7.6 uses the accepted prepared path. P7.7 uses the coordinated
independent-account path. Under burst traffic, P7.6 retains its
collective atomic batch and P7.7 returns individual durable outcomes.
Normal traffic submits accounts serially. These are deliberate
implementation differences under the same offered workload, including
the same fixture clock and maintenance. No split batch is presented as
an atomic collective commit.

The cell output retains each offer, prospective eligibility, reason,
terminal time and measured durable commit time when observed. It
records claims and fake effects, reconciliation, maintenance stages,
queue timing where available, process CPU and I/O counters, sampled
process RSS, process pagefile or swap, page faults, available system
memory, database/journal/WAL size, SQLite pragmas, checkpoint and
reopen time. Seed and timed-wave CPU, I/O, faults and sampled memory
are recorded separately. Process I/O counters include cached I/O and are not
physical-device measurements. The measured worker does not spawn
children during timed waves, so its RSS is the process-tree RSS for
that interval. Sampled peaks may miss brief spikes.

`scripts/summarize_p77_matrix.py` retains all offered outcomes and
reports eligible and all-terminal distributions, complete waves,
durable commit skew, signal-window and seed-inclusive throughput,
protection claims, fake effects, reconciliation, recovery and resource
measures. Missing or conflicting cells are reported explicitly.
The factorial cells have only 12 independent waves each. Their p95
and p99 values are descriptive. Tail cells provide 100 waves each,
and a p99 still represents a single ranked observation.

## Reproduction and resumption

Use the verified offline Python 3.14.11 environment and the two
existing clean worktrees. First run the matrix command without
`--execute` to print its plan. Add `--execute --output <new-directory>`
only for the coordinated window. The output directory must be outside
both worktrees. The runner creates it without overwriting an existing
directory, executes cells sequentially, alternates phase order and
stores one JSONL and stderr file per attempt. For an interrupted run,
repeat with `--execute --resume --output <same-directory>`. A resume
requires the exact saved plan and harness hashes. Complete cells with
matching metadata, a successful completion marker and a verified
content hash are reused. Partial attempts remain intact and a new
attempt is created.

```powershell
$python = '<verified-python-3.14.11>'
$baseline = '<clean-p76-worktree>'
$candidate = '<clean-p77-worktree>'
$commit = '<p77-commit-sha>'
& $python -I -B scripts/run_p77_matrix.py --baseline-root $baseline --candidate-root $candidate --candidate-revision $commit
& $python -I -B scripts/run_p77_matrix.py --baseline-root $baseline --candidate-root $candidate --candidate-revision $commit --execute --output '<new-output-directory>'
& $python -I -B scripts/summarize_p77_matrix.py '<output-directory>'
```

## Provisional window estimate

Four calibration cells ran non-isolated during historical migration,
with one repetition and one wave each. P7.6 five-account/zero-position
fixture setup and wave took 1.86 and 0.56 seconds, and its
100-account/100-position setup and wave took 25.68 and 9.86 seconds.
P7.7 equivalents took 1.79 and 1.28 seconds, and 25.66 and 32.54
seconds. The candidate and harness had uncommitted development changes.
The results support a rough capacity estimate only and must not be
used as a controlled phase comparison.
The [raw calibration](../research/PHASE_07_7_MATRIX_PRELIMINARY.jsonl)
also contains the separate lookup and protective-load probes.

Linear interpolation across account counts, then extrapolation to
three repetitions and four waves per factorial cell, gives roughly
34 hours for the base matrix. The tail extensions add several hours.
Allow **40–100 hours** on the reference host, potentially in multiple
coordinated windows using resume. This is an estimate, not a measured
suite duration. Storage mode, position count, policy complexity,
contention, setup and tail behavior can move the actual time outside
that range. The runner stops on a failed cell and preserves the partial
attempt for diagnosis.

No controlled benchmark has run. The performance gate, sustained
operational behavior, physical power-loss proof and production backend
selection remain open.
