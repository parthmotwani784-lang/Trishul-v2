# Review of `ROLLING_ACCOUNT_REVIEW.md`

Claude's document identifies the reviewed commit as
`d1e581ae0e7e2fe5cd44f0bb05feed9287f2e661`. The current research head before
this follow-up was `58b244735161a15297019f120c05d6b19937e7df`. The review
file remains an untracked, unchanged workspace file. The earlier Python-only
guard at `1c056a8`, the installed SQLite fixture guard at `d1e581a`, and the
later durable cursor at `58b2447` must be distinguished.

## Admission paths

| Review finding | Classification | Current evidence |
|---|---|---|
| The Python-only `RollingFixtureLedger` guard can be bypassed by `reserve_policy` when no database guard is installed | **Confirmed on current head** | The retained `test_rolling_fixture_does_not_fence_other_canonical_entry_points` intentionally demonstrates eleven occupied accounts without `install_rolling_capacity`. |
| `reserve_policy` bypasses the installed SQLite fixture guard | **Already resolved in the fixture** | The installed `rolling_admission_guard` rejects reservation INSERTs without a matching pending claim. The existing single-entry test and new full-capacity regression show no eleventh durable reservation. This guard was already present in the reviewed `d1e581a` source; the review extrapolated the earlier uninstalled-guard counterexample. |
| `reserve_policy_batch` bypasses the installed guard | **Already resolved in the fixture** | Existing batch and partial rollback tests plus the new ten-slot entry-path test reject unclaimed insertion and preserve claims/liabilities. |
| `PreparedAccounts.reserve` bypasses the installed guard | **Already resolved in the fixture** | Existing prepared-entry and new ten-slot entry-path tests reject unclaimed insertion; a matching claim permits canonical authorization. |
| `retry_reconciled` bypasses the installed guard | **Already resolved in the fixture** | Existing retry-entry and new ten-slot tests reject unclaimed insertion; a matching original claim can commit and a duplicate replays. |
| A ten-account cap is enforced across arbitrary production or unguarded databases | **Outside the fixture's stated scope** | It is installed only in a disposable guarded SQLite file. Uninstalled stores, other files and clients able to alter schema or claims are outside its authority. No production integration or access-control guarantee is claimed. |

The four paths are exercised in
[`test_installed_guard_blocks_unclaimed_entry_at_full_capacity`](../../../../tests/integration/test_p77_dependency_probes.py)
and the pre-existing per-path tests. The [guard installation](../../../../scripts/benchmark_p77_arms.py)
creates a trigger on the shared `reservations` table, not a Python-only check
on four selected call sites. An unclaimed trigger abort may surface through a
canonical path as `unknown`/storage failure rather than a clean cap denial;
the tests verify durable absence and reconcile it. This is a usability and
integration limitation, not permission to retry blindly.

## Rotation and recovery

| Review finding | Classification | Current evidence |
|---|---|---|
| Rotation cursor is not durable | **Already resolved in the fixture** | `58b2447` added `rolling_rotation` and `rolling_rotation_signals`. `durable_rolling_order` assigns a signal order and advances the cursor in one SQLite write. Existing tests exercise concurrent signals, same-signal replay, lost acknowledgement and process exits before/after commit. The review was written against `d1e581a`, although it also references some tests and tables introduced later. |
| Rotation proves fair allocations across all restarts and eligibility changes | **Unverified** | The 20-signal test proves equal first opportunities in one ten-account fixture. The re-entry case checks availability and ordering after protective reconciliation, not an actual later admission. Roster changes are deliberately denied; long-run fairness and concurrent process allocation outcomes remain open. |
| An orphan pending claim has no TTL or automatic owner-disappearance recovery | **Confirmed on current head** | It remains pending until explicit reconciliation. No release is permitted merely because time elapsed. This is conservative but can strand capacity; lifecycle automation, fencing and operator policy require separate review. |
| An absent original can be safely resolved and late insertion fenced | **Confirmed on current head** | `durable_rolling_resolve_absent` checks original identity and absence under the SQLite write lock, then changes pending to absent. Existing process-crash tests cover before/after resolution; the reservation trigger rejects a later insert. |
| A committed original becomes absent on reconciliation | **Already resolved in the fixture** | The review's description is incorrect: if a reservation exists, `durable_rolling_resolve_absent` returns `replayed` and does not mark the claim absent. Existing lost-acknowledgement tests and exact liability checks keep that capacity occupied. The function checks the reservation record; it does not itself invoke `ledger.reconcile`. |
| An uncertain recovery result can safely release capacity | **Already resolved in the fixture** | A new test advances the clock by two days and injects a storage failure before the resolution commit. The result is `unknown`, the pending claim remains occupied on reopen, and only a subsequent successful absence resolution fences it. Elapsed time alone changes no claim state. |
| Claim and admission happen in a single transaction | **Unverified as stated; the description is incorrect** | A durable pending claim is committed **before** admission. A successful reservation INSERT and its transition of the claim to committed share the reservation transaction. A pending claim intentionally survives a crash between those two transactions. |

## Confirmed release defect and correction

An extension to the existing protective-cancellation test exposed a real
defect at `58b2447`: after a cancellation report and flat exposure publication,
`durable_rolling_release` could release the claim **before** the Guardian
protective action was reconciled. The existing test previously checked release
before the report and after reconciliation, missing the intervening boundary.

The fixture's Python occupied set and SQLite occupied view now both include
accounts with `guardian_protective` statuses other than `reconciled` or
`expired`. The strengthened existing test first failed with
`rolling_claim_released` at that boundary and passes after the correction;
it still proves release succeeds only after reconciliation. This is a
benchmark-fixture correction, not a canonical Guardian or production change.

## Monitoring and performance

| Review finding | Classification | Current evidence |
|---|---|---|
| Protection is available during finite admission load and pause | **Confirmed on current head** | Existing ten-account / 20-arrival and all-ten-paused tests read Guardian state, complete the finite protective actions and reconcile them. They are bounded synthetic checks. |
| Occupied accounts are continuously monitored and protected in deployment, with no starvation | **Unverified** | The fixtures do not implement or qualify an always-running deployment monitor, unbounded arrival fairness, physical durability or live execution. |
| Trigger overhead was below 5%, with 1,080–1,200 operations/s and sub-5-ms protective latency | **Unverified and unsupported by the cited report** | The review's table does not match the retained data. The `d1e581a` report has unisolated, four-account signal p95s of 237.44 ms clear and 242.18 ms mixed in a two-wave sample; it reports protective queue p95 22.49 ms, not a sub-5-ms bound. No matched no-guard baseline establishing a percentage overhead is present. The later `58b2447` four-wave diagnostic measured protective durable-claim p95 57.81 ms and a mixed four-account complete-signal p95 665.61 ms. Neither is controlled qualification. |
| No latency distribution or resource observations exist | **Already resolved in available evidence** | Both retained research reports contain p50/p95 distributions and limited CPU, endpoint working-set and SQLite-file-size observations. They do not supply comprehensive peak memory, host I/O or controlled tail qualification. |

## Validation and limits

The original review file was not edited. The follow-up reuses the existing
per-path, final-slot, rotation, lost-ack, process-crash, partial-fill and
protection tests; adds the full-capacity four-path and orphan-storage-failure
cases; and strengthens the existing cancellation boundary test. The focused
durable selection passed 53 tests; the broader dependency, benchmark, shadow
and Guardian suite passed 293 tests. Ruff, formatting and Linux-targeted mypy
passed. SQLite
remains authoritative. Production enforcement, continuous monitoring,
long-run fairness, physical durability and all original Phase 7.7 acceptance
gates remain open. No benchmark or live connectivity was run for this review.
