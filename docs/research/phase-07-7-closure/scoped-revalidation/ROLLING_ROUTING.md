# Rolling-account routing: offline correctness prototype

**Historical prototype:** the later [durable SQLite experiment](../durable-rolling/REPORT.md)
adds fixture-only claims and triggers, tests the bypass and records diagnostic
results. The limitations and counterexample below describe the earlier guard.

This is an incomplete synthetic experiment based on draft PR #28 source
`3f520c6107c2aa5b8d96ce1b545c3c8b4815177c`. The current branch is
`research/p77-rolling-routing`. The owner identified the earlier standalone
archive, not committed to PR #28. Its local ZIP was retained as
`ROLLING_ORIGINAL.zip`, SHA-256
`68cf783374e275d920cddb8c36639447cb4a50ce83b4ad5ca55644b8e0e698fd`.
Its prior trials used an unisolated Python 3.12 compatibility harness; their
timings are not pinned or qualifying. Existing
`benchmark_integrated_guardian.seed` and Guardian fixtures provide the source
accounts, canonical evidence, priority writer and durable SQLite ledger.
No production routing, database schema, dependencies or risk semantics change.

## Prototype and occupancy

`RollingFixtureLedger` and `rolling_fixture_route` in the existing
`scripts/benchmark_p77_arms.py` are fixture-only. Selection traverses a given
ordered immutable set of offers from a supplied rotation index, tries a maximum
of four new admissions, and lets the canonical Risk Authority and Guardian
evaluate each. A failed candidate is skipped, while a cap, unknown outcome,
replay or conflicting signal ends the attempt. The shared priority writer
continues to prioritize protective work. The proposed numbers are not approved
production policy.

The conservative occupied set includes any account with reserved or committed
liability, a nonterminal or unknown reservation, an internal exposure record,
a verified position or reservation member, unresolved conflicts or terminal
reviews, or exposure that is missing, non-ready, not yet valid or expired.
Unknown evidence is treated as occupied because an empty account cannot be
proven. A protective receipt alone does not release the slot: the synthetic
closure case leaves it occupied until the canonical exposure reconciliation
commits. This definition may reduce availability when evidence is unavailable.

For callers using this fixture guard, occupancy and the ten-account cap are
checked inside the same `BEGIN IMMEDIATE` transaction as the existing
reservation. Signal identity is checked by decoding durable reservation requests
within that transaction; a conflicting same-ID signal is refused, and no more
than four accounts with the same signal can be newly reserved through the guard.
The scan includes terminal reservations and thus deliberately never reopens the
same signal's quota after closure. This is conservative and potentially
expensive; no timing evidence is claimed. Original request IDs and canonical
proof, Guardian, session, expiry, risk and liability checks are unchanged.

The route uses the existing writer's wave lock and unknown-outcome fence.
The original request must reconcile after the in-flight operation finishes
before that writer accepts another wave. The fence is local to that writer;
it is not a durable system-wide intake fence across independent writers or
restart. SQLite transaction recovery and the durable reservation can be
reconciled by the original request, but there is no durable routing journal
proving that every lost client acknowledgement was reconciled before new intake.

## Observed correctness and counterexample

The pinned Python 3.14.11 runtime imported this branch's `src` explicitly.
The original archive's `limits.py` and `cap.py` completed successfully under
the pinned runtime on this checkout; the outputs are retained as
`rolling-pinned-limits.txt` and `rolling-pinned-cap.txt`. Those are correctness
checks, not controlled timing, and the original cap test is serial only.
Deterministic synthetic tests exercised 100 registered accounts and the last
two available slots, concurrent contenders for the tenth slot, a repeated
signal with another rotation, concurrent same-signal attempts, changed signal
evidence, duplicate original requests, Guardian kills, two and zero eligible
accounts, stale exposure, exact liabilities, lost acknowledgement and separate
process exits immediately before/after commit. A finite concurrent fixture
submitted six protective actions while four new accounts were admitted; all
six reconciled. This is not continuous monitoring or a sustained starvation
proof. All retained synthetic effects were reconciled or checked on reopen.

An initial prototype admitted eight accounts when the same signal was retried
with a new rotation. The transaction-time durable signal check corrected that
reproduced case. Earlier tests assumed fixture signals differed per account;
they were corrected to construct explicit same-signal or different-signal
inputs. A crash-test setup initially used strict Python-object validation on
JSON lists; JSON validation corrected the fixture. A no-eligible test initially
reused a synthetic control ID, then passed with distinct IDs.

**System-wide cap counterexample:** after ten guarded admissions, an existing
canonical `reserve_policy` entry point still committed an eleventh account.
The canonical risk and Guardian checks remained active; the experimental cap
was never installed on that other path. The synthetic regression deliberately
records this counterexample. The policy therefore cannot be represented as a
safe system-wide cap. A design that makes every admission and uncertain
outcome participate in one durable authority requires separate review; the
experiment does not silently alter the canonical database or authority.

In a small two-signal, ten-account fixture, strict order and supplied rotation
both gave eight distinct eligible accounts admissions. Strict order made four
additional attempts at already occupied accounts; rotation avoided those
attempts. This is not evidence of long-run fairness: cursor persistence,
multiple processes, release/re-entry and restart fairness remain untested.

The previous source was not benchmarked against this prototype. Required
rolling-specific coverage remains incomplete: independently produced
drawdown/revocation and eligibility races, partial fills and confirmed release
across consecutive signals, competing shared portfolios, cross-writer
uncertainty, durable signal-routing ownership, continuous monitoring,
bounded sustained protection under continuing arrivals, and complete fairness
across restart. Do not promote or use this fixture for operational routing.

## Validation and next gate

The full related run passed 238 existing and rolling tests before the final
additional no-eligible, changed-signal and bypass counterexample cases. The
final rolling-specific run passed 17 tests. Ruff formatting and
lint and Linux-targeted mypy were checked. Some earlier exploratory test runs
failed as described above; no failures have been discarded or reclassified as
acceptance. No timing matrix or controlled benchmark was started because the
required correctness proof and system-wide authority do not yet exist. The
requested 1/2/3/4/5/10-account comparison and all latency, resource and
protection distributions therefore remain unmeasured.

The original 99% admission, 20 ms singleton, complete 100-account 500 ms,
durability and sustained-protection gates remain open. A four-account signal
would not qualify the 100-account signal gate. SQLite stays authoritative and
Phase 7.7 remains open; no merge or promotion was performed.
