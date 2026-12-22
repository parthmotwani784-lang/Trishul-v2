# Benchmark-only readiness prototype

The `readiness` cell arm uses the existing scoped ledger, PreparedAccounts
projections, canonical preflight and priority Guardian writer. It concurrently
prepares at most eight accounts outside the writer. It constructs admission
evidence from the ready account while retaining the original request and
economic fields. It submits each original once through the existing writer
and ledger reservation. The ledger checks Guardian, session, account and
portfolio versions, liabilities, policy, quote and expiry inside its normal
authorization transaction.

Readiness polls when preparation is unavailable, with a five-second benchmark
bound and the original request deadline. The code does not assert that an
unavailable projection is necessarily an incomplete publication. The regular
writer is free during preparation and protection uses its existing priority
queue. An unknown result stops the remaining wave and subsequent waves require
reconciliation. Guardian refusals are not retried. Records include preparation
attempts, whether a plan was supplied, whether locked authorization consumed
the prepared plan, and whether canonical recalculation occurred.

The [non-isolated diagnostic](readiness-diagnostic-instrumented.jsonl) used
one fresh trial for each arm in the singleton, five-independent and
five-shared workloads. It is functional evidence, not timing qualification.
The worktree was dirty, and its recorded hashes identify the measured
harness. A subsequent change added cross-wave blocking after uncertainty.
The earlier [diagnostic attempt](readiness-diagnostic.jsonl) is retained.

| Workload | Baseline | Scoped | Readiness | Readiness plan consumed |
| --- | ---: | ---: | ---: | ---: |
| Singleton | 1/1 | 1/1 | 1/1 | 1/1 |
| Five independent | 4/5 | 4/5 | 4/5 | 4/5 |
| Five shared | 3/5 | 3/5 | 3/5 | 1/5 |

All denominators are original eligible offers. Both protective actions in
each concurrent arm committed. The shared readiness case recalculated three
times under the canonical transaction, and Guardian refused one offer before
authorization. Its complete-wave count was zero. This small sample does not
demonstrate an admission or latency improvement.

The tests cover expiry during waiting, a shared incomplete feed pair, a
Guardian kill after preparation, independent/shared preparation, exact
reopening and discarded commit acknowledgement. Existing grouped and shadow
tests remain separate. Further concurrency, protective starvation, process
crash and broader risk-change coverage remain necessary before qualification.

## Controlled comparison

The following serial command prepares 1, 5 and 10 accounts across independent
and shared risk domains, preserving the existing matched fixtures. Run it
only after a new owner-confirmed isolated window and host verification.
Use a clean pinned checkout, the approved interpreter and P7.6 fixture.
Each invocation writes a distinct file. Preserve interrupted files and use
the host telemetry procedure in [ISOLATED_WINDOW.md](ISOLATED_WINDOW.md).
The individual cell command validates source, fixture and dependency hashes.

```powershell
$Source = (Get-Location).Path
$Revision = (git -C $Source rev-parse HEAD).Trim()
$FixtureRevision = 'e3514c79cfa668af520a775876745d43460fc594'
$Output = Join-Path $env:TEMP ('p77-readiness-' + (Get-Date -Format yyyyMMdd-HHmmss))
New-Item -ItemType Directory -Path $Output -ErrorAction Stop | Out-Null
$Cohorts = @(
  @{ Count = 1; Portfolio = 'independent'; Traffic = 'normal'; Extra = @('--uncontended') }
  @{ Count = 5; Portfolio = 'independent'; Traffic = 'burst'; Extra = @('--matched-offset-ms','1') }
  @{ Count = 5; Portfolio = 'shared'; Traffic = 'burst'; Extra = @('--matched-offset-ms','1') }
  @{ Count = 10; Portfolio = 'independent'; Traffic = 'burst'; Extra = @('--matched-offset-ms','1') }
  @{ Count = 10; Portfolio = 'shared'; Traffic = 'burst'; Extra = @('--matched-offset-ms','1') }
)
foreach ($Cohort in $Cohorts) {
  foreach ($Arm in @('baseline','scoped','readiness')) {
    $Target = Join-Path $Output "$($Cohort.Count)-$($Cohort.Portfolio)-$Arm.jsonl"
    $Extra = $Cohort.Extra
    & $Python -I -B scripts/benchmark_p77_cell.py --source-root $Source `
      --fixture-root $Fixture --revision $Revision --fixture-revision $FixtureRevision `
      --phase p77 --accounts $Cohort.Count --positions 0 --portfolio $Cohort.Portfolio `
      --traffic $Cohort.Traffic --journal delete --waves 1 --repetitions 10 `
      --fixture-timing coherent --arm $Arm --label controlled --isolation-confirmed `
      @Extra 2> "$Target.stderr" | Tee-Object -FilePath $Target | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Interrupted cell $Target" }
    (Get-FileHash $Target -Algorithm SHA256).Hash | Set-Content "$Target.sha256"
  }
}
```

Verify input digests, eligibility, actual maintenance release lag and original
identities across arms before comparing outcomes. Report all offers, total
latency from original arrival, protection, transaction occupancy and recovery.
Ten singleton trials cannot establish a robust tail. The 100-account,
sustained-protection and all original Phase 7.7 gates remain open.
