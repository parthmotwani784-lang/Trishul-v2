# Phase 7.7 matched replay and singleton diagnosis

This follow-up starts at draft PR #28 head `96d5bdb`. The [44-cell controlled evidence](../controlled-2e44fc6/REPORT.md) remains the acceptance record. The new measurements are non-isolated diagnostics on pinned CPython 3.14.11 and SQLite 3.55.0.

## Why 151 payloads differed

Rechecking the archive SHA-256, all 44 completed-cell markers and each marked JSONL digest gave 2,592 experimental-to-baseline offer pairs. All intent IDs and per-offer eligibility flags agreed. All 151 mismatches came from the single maintained account, with 49 in wave two and 51 each in waves three and four. There were 44 scoped, 45 shadow, 44 cap-two grouped, nine cap-five grouped and nine cap-ten grouped differences.

For 133 of the 151 pairs the prior wave completed a different number of maintenance iterations and had a different multiset of stage, status and reason. The other 18 differed in the maintenance history before that prior wave. In all 151 pairs the visible evidence timestamps agreed. The closed-loop worker keeps updating while the signal runs, incrementing checkpoint and feed sequences and extending the Guardian predecessor chain. The next offer is built from the resulting durable evidence. The archive stores original digests and timestamps, so it cannot prove which serialized field changed in each pair. It establishes where the differences occurred and their association with preceding maintenance. It does not establish a treatment-only effect.

## Matched replay contract

`--matched-offset-ms` runs one concurrent burst per fresh copy of the same seed database. It builds all original offers and their eligibility flags before the race. It also uses the existing complete-maintenance evidence builder to prepare one checkpoint, both exposure reports and the Guardian observation for the maintained account. The episode releases this maintenance request at the configured offset from original offer launch. Its four publications run in causal order using the existing priority writer. Each publishes through the same canonical ledger APIs. The raw rows store the scheduled and actual arrival times, all original offer, maintenance and protection payload digests, and all eligibility flags.

OS wake-up and transaction order can vary. Actual outcomes, evidence writes, protection claims and liabilities are retained. The requested offset fixes the maintenance request's arrival schedule. It does not fix the start time of every dependent publication. The next trial starts from a fresh fixture, so a divergent commit never receives a fabricated successor. The original multi-wave workload remains available as the closed-loop comparison. Compare its outcome and safety distributions separately from matched replay.

The scoped arm now reuses the version tuple already read by canonical preparation in the same SQLite snapshot. It matches the connection, account and portfolio before accepting that tuple. The existing time, version, liability, budget and checkpoint checks still guard context reuse, and the canonical plan and Guardian checks still run. A peer change falls back to canonical evaluation. Deterministic tests cover the single version read, exact plan/proof and liability parity, half-open expiry, publication and clock checks, protective priority between commits, uncertain acknowledgement and reopen.

## Singleton latency

The diagnostic ran eight serial blocks of six fresh singleton trials in mirrored baseline/scoped and profiling off/on order. Every block used the same original offer payload and 12/12 eligible offers committed per arm and profiling setting. Each committed offer replayed after reopening, with exact liabilities checked. The raw [diagnostic JSONL archive](singleton-diagnostic.jsonl.gz) preserves elapsed/process CPU time, counters, stage timings, and fixture, lockfile and harness identities. Archive SHA-256 is `0917c7d4859097f5cca0f879fa39b99f3d0a83f76a44a5f2030f7fc777ecbc80`. The measured harness predates the final matched-only setup placement and a type annotation correction, so use the raw harness hashes to identify the measured files.

| Profiling off, ms p50 / p95 | Baseline | Scoped |
| --- | ---: | ---: |
| Offer construction and eligibility precheck | 18.79 / 51.22 | 26.45 / 46.53 |
| Account registration and refresh | 8.00 / 15.40 | 12.04 / 20.16 |
| Original signal to durable commit | 58.53 / 114.31 | 73.51 / 130.89 |
| Offer to durable commit | 28.46 / 47.10 | 38.20 / 63.52 |
| Offer to terminal outcome | 40.16 / 63.13 | 53.27 / 86.78 |
| Priority writer queue | 0.06 / 0.18 | 0.09 / 0.54 |
| End-to-end writer operation, including post-commit refresh | 38.08 / 56.37 | 49.52 / 80.53 |
| SQLite write transaction acquisition | 0.12 / 0.22 | 0.17 / 0.33 |
| Uninterrupted write hold through commit | 8.79 / 11.95 | 10.49 / 18.61 |
| SQLite `COMMIT` call within the write hold | 2.62 / 2.93 | 3.01 / 3.44 |
| Offer-to-commit remainder after subtracting acquisition and write hold per offer | 19.57 / 35.09 | 27.58 / 45.20 |
| Offer-to-terminal remainder after subtracting queue and writer operation per offer | 2.50 / 6.58 | 3.74 / 6.28 |

The remainders include harness, runtime and scheduling costs. The first also includes writer work before acquisition. The second includes caller-side wait and notification outside the measured operation. Neither is a measurement of scheduler delay alone. The SQLite commit timer measures the synchronous SQLite call, with no native flush decomposition. P95 is the largest of 12 samples and is sensitive to host variation.

| Profiled function or stage, mean ms per repetition | Baseline self / inclusive | Scoped self / inclusive |
| --- | ---: | ---: |
| Writer-side prepare from ready account, canonical function | 0.10 / 27.20 | 0.09 / 26.31 |
| Account preparation, main and writer combined | 0.25 / 31.48 | 0.26 / 34.90 |
| Contract validation, native validator plus callbacks | 23.00 / 48.93 | 23.12 / 49.46 |
| Canonical serialization | 1.48 / 45.48 | 1.51 / 45.42 |
| Record digest, including its serialization | 0.56 / 39.55 | 0.54 / 39.43 |
| Writer account and portfolio exposure reads combined | 0.08 / 4.34 | 0.07 / 2.37 |
| Rule evaluation | 0.13 / 4.14 | 0.13 / 4.06 |
| Guardian admission guard | 0.23 / 4.41 | 0.23 / 4.40 |

The opt-in profiler records per-thread call counts, exclusive function time and inclusive time. Parent and child timings overlap. Exclusive time omits traced child calls, so JSON encoding and hashing appear in native or library child rows. The table sums row times across threads where indicated and is not an elapsed critical path. Locks include intentional waits. The SQL timer covers `Connection.execute` and `executemany` calls, with separate verb and sampled/outside-write counts and durations. A bulk call is one API call. Cursor fetching is separately visible in the profile and SQLite iterator work can appear in its caller.

Across 12 profiled repetitions per arm, baseline to scoped went from 1,968 to 1,908 SELECT calls, 1,236 to 1,200 canonical serializations and 744 to 708 record digests. The SELECT reduction was entirely outside sampled writes, 1,632 to 1,572. Each arm made 336 sampled SELECTs, 72 INSERT calls, 24 UPDATE calls and 12 commits. SELECT API time averaged 21.99 ms baseline and 22.99 ms scoped per profiled repetition across the threads. INSERT plus UPDATE averaged 3.71 and 4.14 ms. Both arms missed the exposure cache 24 times in these cold trials. Scoped preflight reused the validated context 12 times with zero expiry rejections or canonical fallbacks in this fixture.

Profiling raised baseline median offer-to-commit from 28.46 to 81.37 ms and scoped from 38.20 to 94.69 ms. Median repetition process CPU went from 62.5 to 203.1 ms and from 109.4 to 218.8 ms respectively. These observer costs include profile collection and thread scheduling effects. Use profile data for attribution, instrumentation-off data for latency, and an isolated window for acceptance evidence.

The measured bottleneck is the work before SQLite write acquisition. The median baseline remainder through commit was 19.57 ms before adding the 8.79 ms hold, while queueing and acquisition were sub-millisecond. The profile locates substantial work in canonical preparation, contract parsing, repeated serialization and read-side SQLite activity. Commit and policy rule evaluation are smaller measured contributors. The scoped arm eliminated some repeated work without a measured latency win on this host. An isolated matched run is needed to distinguish its effect from shared-host variation.

## Protective instrumentation

Each protection row records the synthetic action expiry and the fixture time at observed durable claim, if any. The fixture miss flag compares the claim time or observed terminal time with the action's half-open expiry. The bounded writer miss flag detects an expired queue item, a started job with no result by the deadline, or observed queue-plus-operation time at or beyond its five-second limit. A protective job that never reaches the submission barrier has its own arrival-miss flag. These are separate from the 500 ms complete-signal target. The singleton diagnostics had no protection work. Matched concurrent correctness tests exercise production of the fields without treating timing as safety qualification.

## Next controlled run

Run the eight cells below only after the owner confirms a new isolated window and host verification passes. Use the existing pinned environment, a clean checkout at the reviewed follow-up commit, the unchanged `e3514c79` fixture, and a fresh output directory outside both worktrees. Capture the same host telemetry as the [isolated window runbook](ISOLATED_WINDOW.md). The command runs serially using PowerShell. Set `$Python` and `$Fixture` to those existing local paths first.

```powershell
$Source = (Get-Location).Path
$Revision = (git -C $Source rev-parse HEAD).Trim()
$FixtureRevision = 'e3514c79cfa668af520a775876745d43460fc594'
$Output = Join-Path $env:TEMP ('trishul-p77-matched-' + (Get-Date -Format yyyyMMdd-HHmmss))
New-Item -ItemType Directory -Path $Output -ErrorAction Stop | Out-Null

$Common = @('-I', '-B', 'scripts/benchmark_p77_cell.py',
  '--source-root', $Source, '--fixture-root', $Fixture, '--revision', $Revision,
  '--fixture-revision', $FixtureRevision, '--phase', 'p77', '--positions', '0',
  '--policy', 'manual', '--journal', 'delete', '--waves', '1', '--repetitions', '10',
  '--fixture-timing', 'coherent', '--label', 'controlled', '--isolation-confirmed')

$Cells = @(
  @{ Name = 'singleton'; Accounts = '1'; Portfolio = 'independent'; Traffic = 'normal';
     Extra = @('--uncontended'); Arms = @('baseline', 'scoped') }
  @{ Name = 'matched-independent'; Accounts = '5'; Portfolio = 'independent'; Traffic = 'burst';
     Extra = @('--matched-offset-ms', '1'); Arms = @('scoped', 'baseline') }
  @{ Name = 'matched-shared'; Accounts = '5'; Portfolio = 'shared'; Traffic = 'burst';
     Extra = @('--matched-offset-ms', '1'); Arms = @('baseline', 'scoped') }
  @{ Name = 'singleton-profile'; Accounts = '1'; Portfolio = 'independent'; Traffic = 'normal';
     Extra = @('--uncontended', '--instrument'); Arms = @('scoped', 'baseline') }
)

foreach ($Cell in $Cells) {
  $Reference = $null
  $Extra = $Cell.Extra
  foreach ($Arm in $Cell.Arms) {
    $Path = Join-Path $Output "$($Cell.Name)-$Arm.jsonl"
    & $Python @Common --accounts $Cell.Accounts --portfolio $Cell.Portfolio --traffic $Cell.Traffic `
      --arm $Arm @Extra | Tee-Object -FilePath $Path | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Failed cell $Path" }
    $Rows = @(Get-Content $Path | ForEach-Object { $_ | ConvertFrom-Json })
    if ($Rows.Count -ne 11) { throw "Incomplete cell $Path" }
    if ($Cell.Traffic -eq 'burst') {
      $Inputs = ($Rows | Select-Object -Skip 1 | ForEach-Object {
        $_.waves[0].matched_inputs | ConvertTo-Json -Compress -Depth 10
      }) -join "`n"
    } else {
      $Inputs = ($Rows | Select-Object -Skip 1 | ForEach-Object {
        $_.waves[0].calls[0] | Select-Object admission_digest, eligible_before_offer |
          ConvertTo-Json -Compress
      }) -join "`n"
    }
    if ($null -eq $Reference) { $Reference = $Inputs }
    elseif ($Reference -cne $Inputs) { throw "Unmatched inputs in $Path" }
    (Get-FileHash $Path -Algorithm SHA256).Hash | Set-Content "$Path.sha256"
  }
}
```

The smaller run isolates the independent singleton and uses five independent and five shared accounts to check sensitivity to portfolio coupling. It leaves the full closed-loop and 100-account capacity gates open. Compare adverse samples, actual release lag, writer and protective results, and preserve every eligible original in its denominator. The 99% admission, 20 ms singleton p95, 500 ms complete 100-account signal, protective safety and starvation, exact liability and durable recovery targets remain in force.
