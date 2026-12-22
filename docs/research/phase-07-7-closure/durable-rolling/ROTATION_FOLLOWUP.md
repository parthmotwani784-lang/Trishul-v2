# Durable rotation and refusal audit

Offline continuation of `d1e581ae0e7e2fe5cd44f0bb05feed9287f2e661` on
`research/p77-rolling-routing`. This is not an approved production rule.
SQLite remains authoritative and Phase 7.7 remains open.

## Refusal audit

The 14 earlier `rolling_occupancy_cap` refusals in diagnostic 05 were audited
by replaying the retained row sequence and the documented fixture initial
state. Four were in clear waves: two auxiliary occupied accounts plus eight
previous commitments. Ten were in mixed waves: two auxiliary plus three
roster positions plus five previous commitments. The reconstruction reaches
ten for each refusal. The old records did **not** contain a transaction-time
occupancy snapshot, so this supports rather than independently proves the
individual decisions. The [audit script](audit-refusals.py) and
[results](audit-refusals.json) retain the reconstruction. No unjustified
refusal was found from those records.

The new diagnostic records occupied account keys and count inside the claim
write transaction. All 28 new cap refusals directly recorded ten occupied
accounts. No observation was excluded.

## Routing and safety

The existing fixture now stores a stable roster, a next rotation index and a
per-signal original digest, roster and starting index in the same SQLite
database. Assignment and advancing the cursor occur in one write. Retrying the
same signal replays its original order; changed identity or roster fails
closed. Concurrent assignment is serialized by SQLite. This advances the
cursor on assignment, including signals with no resulting admission: it is a
fairness rule for starting opportunities, not proof of equal allocations.

Twenty concurrent/repeated signal assignments gave each of ten accounts two
first opportunities; retries retained their original order after reopening.
Separate-process exits immediately before and after assignment commit and a
lost acknowledgement also preserved a single cursor advance. A position that
was unavailable in one order was observed flat after protective reconciliation
and appeared later in the subsequent rotation. That case checks occupancy and
order, not a fresh Guardian admission after re-entry. Strict order versus
rotation was previously checked across a reopen: both admitted eight accounts
over two signals; strict order attempted four occupied accounts first. Wider
arrival distributions, all accounts receiving actual opportunity while others
remain occupied, roster migration, long-run fairness and real-time scheduling
remain unverified.

New tests cover durable rotation, same-signal retry, lost acknowledgement,
process crash around cursor commit, account re-entry observation, protection
while the writer's admission wave is fenced, and process crashes before and
after a protective claim commit. Additional separate-process probes cover both
sides of the claim and absent-release commits, and an uncertain tenth claim
blocks an eleventh until the original is reconciled and fenced. Existing final-slot thread/process, duplicate
identity, partial-fill, claim and reservation lost-acknowledgement, restart,
protective cancellation/reconciliation and ten-account protection tests were
reused without modification. Tests exercise single, batch, prepared and
`retry_reconciled` reservation paths through the same guarded synthetic store.
The trigger guards reservation inserts; it is not a tamper-resistant boundary
against a process allowed to alter the database schema or claim records.

Existing finite sustained-load fixture monitors ten occupied accounts through
20 incoming attempts and reconciles ten protective actions; the new paused
fixture repeatedly reads Guardian state and reconciles protective actions for
all ten occupied accounts while new admission is fenced. This does not establish an always-running monitor,
fair priority under unbounded arrivals, all crash points in protective effects,
or physical durability. Claim/release lifecycle and exposure freshness remain
conservative; they must not release an uncertain slot.

Reused regression cases include `test_durable_rolling_pending_claim_blocks_final_slot_across_connections`,
`test_durable_rolling_final_slot_race_across_processes`,
`test_durable_rolling_duplicate_identity_with_changed_payload_is_refused`,
`test_durable_rolling_partial_fill_remains_occupied`,
`test_durable_rolling_lost_ack_keeps_capacity_and_identity`,
`test_durable_rolling_process_crash_retains_slot_until_reconciled`,
`test_durable_rolling_release_after_confirmed_protective_cancel` and
`test_durable_rolling_all_ten_occupied_protected_during_load`.
New cases are `test_durable_rolling_reconciliation_retry_requires_exact_claim`,
the three `test_durable_rotation_*` identity/concurrency, lost-ack and process-crash
cases plus `test_durable_rotation_sees_account_reenter_after_reconciliation`,
`test_durable_pending_claim_does_not_block_monitoring_or_protection`,
`test_all_ten_occupied_are_monitored_and_protected_while_admission_paused`,
`test_durable_protective_claim_process_crash_keeps_slot`,
`test_durable_claim_and_absent_release_process_crash` and
`test_uncertain_tenth_claim_blocks_eleventh_until_fenced`. The broad related
run passed 282 tests; the four claim/absent-release crash cases and the two
subsequently added all-ten-paused and uncertain-tenth cases passed separately.
The final combined durable regression selection passed 47 tests. Ruff,
formatting and Linux-targeted mypy passed.

## Matched unisolated diagnostic

The pinned CPython 3.14.11 environment ran four fresh-store repetitions per
group in clear and mixed scenarios, with reversed group order on alternate
repetitions. Each store had 100 registered roster accounts and two auxiliary
occupied protection accounts; the mixed scenario additionally had three open
positions and two Guardian-breached accounts. There was no concurrent
maintenance. Durable rotation assignment and construction of all 100 original
offers are included in selection time; canonical admission preparation is
measured inside per-offer and signal time, and canonical final risk/Guardian
checks still run. Protection work ran concurrently through the priority writer.
The signal time begins before roster construction and selection, but ends at
the final offer terminal result; only fully committed waves are labeled
complete-signal time. Per-offer time begins after selection and includes
canonical preflight, claim and final admission. A preflight plan was available
for all 200 selected offers; it is not an independently certified eligibility
denominator. Matching selected-account offer digests did not differ within each
scenario. All selected offers remain in the denominator.

| Scenario | New-account limit | Committed / selected | Complete / waves | Complete signal p50 / p95 ms | Incomplete terminal p50 / p95 ms | All-offer p50 / p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| Clear | 1 | 4/4 | 4/4 | 293.31 / 391.92 | — | 85.11 / 167.11 |
| Clear | 2 | 8/8 | 4/4 | 357.06 / 396.61 | — | 68.85 / 105.66 |
| Clear | 3 | 12/12 | 4/4 | 340.61 / 442.40 | — | 56.99 / 126.88 |
| Clear | 4 | 16/16 | 4/4 | 422.79 / 453.62 | — | 54.89 / 105.73 |
| Clear | 5 | 20/20 | 4/4 | 455.38 / 513.08 | — | 49.92 / 94.94 |
| Clear | 10 | 32/40 | 0/4 | — | 788.62 / 817.88 | 61.61 / 100.97 |
| Mixed | 1 | 4/4 | 4/4 | 254.91 / 332.62 | — | 91.45 / 112.09 |
| Mixed | 2 | 8/8 | 4/4 | 329.83 / 342.56 | — | 53.89 / 114.82 |
| Mixed | 3 | 12/12 | 4/4 | 400.68 / 407.63 | — | 51.73 / 103.97 |
| Mixed | 4 | 16/16 | 4/4 | 429.61 / 665.61 | — | 58.79 / 120.09 |
| Mixed | 5 | 20/20 | 4/4 | 486.83 / 530.94 | — | 54.93 / 106.96 |
| Mixed | 10 | 20/40 | 0/4 | — | 600.66 / 808.46 | 41.08 / 95.71 |

Nearest-rank p95 of four waves is their maximum. Selection p95 ranged from
203.96 to 316.96 ms except clear-three at 241.30 ms; the full per-group
selection, preflight, success/terminal and maximum distributions are in the
[summary](durable-rotation-summary-01.json). Across 96 protective actions,
durable-claim latency p50/p95/max was 38.38/57.81/65.99 ms, with zero fixture
or writer deadline misses and all 96 reconciled. All 172 committed offers
replayed; all 28 refused offers were absent. Main-process CPU p50/p95 was
437.5/796.9 ms per wave, endpoint working set ranged 88.7–125.6 MiB, SQLite
file sizes 4.98–5.11 MiB, writer startup p50/p95 0.336/0.420 ms, and initial
seed warmup 19.92 s. These are not complete host utilization or peak memory.

The raw [JSONL](durable-rotation-diagnostic-01.jsonl), [summary](durable-rotation-summary-01.json),
scripts and [checksums](FOLLOWUP_SHA256SUMS.txt) preserve the run and audit.
Source and harness hashes are recorded in the raw header; the source tree was
dirty at measurement time. Measurements are unisolated diagnostics, not
qualification, and four accounts never qualify the existing complete
100-account 500 ms gate. No broker, production database, main branch, merge or
promotion was involved. The 99%, singleton 20 ms, complete 100-account 500 ms,
sustained-protection and physical-durability gates remain open.
