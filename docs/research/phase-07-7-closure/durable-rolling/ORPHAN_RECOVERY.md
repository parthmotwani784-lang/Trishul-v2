# Bounded orphan-claim recovery

This offline follow-up starts at `c38a8af46c87b07d558f84e41229148fd8659eef`
on local branch `research/p77-rolling-routing`. It uses the existing guarded
disposable SQLite store and canonical `GuardianLedger.reconcile`.

`durable_rolling_recover_pending` reads at most 100 pending original requests
in deterministic account/intent order. It validates their original account,
intent and digest, then asks canonical reconciliation for the durable outcome.
Unknown or conflicting outcomes do not release a claim. A committed original
is retained; normal closure and protective reconciliation still govern release.
If an original is absent, recovery acquires the existing SQLite write lock,
rechecks claim identity and reservation absence, and atomically fences the
claim as absent. A delayed original INSERT is rejected after fencing. If an
admission commits between the initial read and the fencing transaction, recovery
returns replayed and keeps the committed reservation. No owner lease or TTL is
used as evidence of absence.

Already fenced claims are omitted from later scans. Concurrent scans can both
observe pending state; the transaction recheck makes repeated absence resolution
idempotent. The existing explicit absence resolver also now recognizes an
already fenced original as absent. Invalid stored request records are reported
unknown without freeing their capacity. A discovery/read error can stop the
invocation; no claims are released by that failure.

## Evidence

The existing final-slot thread/process, original-identity, partial-fill,
reservation-crash, claim/absence-release-crash, lost-acknowledgement, Guardian
and protection checks were reused. The existing separate-process crash fixture
was extended with recovery as a third operation, covering crashes immediately
before and after its commit. New cases cover concurrent/repeated sweeps,
successful fresh admission after recovery, recovery acknowledgement loss,
an admission committing during recovery, unavailable authoritative state and
stale evidence. The committed reservation in the concurrent fixture remains
occupied and replays; absent originals cannot insert after the fence.

The [retained regression output](ORPHAN_RECOVERY_TESTS.txt) records 60 passing
tests with 111 deselected, using pinned Python 3.14.11 and this checkout's
source. Two concurrent synthetic recovery scans recorded four per-request
resolution durations of 19.89, 35.07, 25.16 and 45.55 ms, including duplicate
observations of the same pending requests. Those are shared-host test
observations, not a controlled performance bound. Both scans completed, a
subsequent scan was empty, and a fresh original request used recovered capacity.
An early test wrongly assumed the Python exposure-only set included pending
claims; its assertion was corrected to include the durable claim view. Another
early assertion used the persisted fixture-clock view as a current-time
freshness check; the test now checks current exposure and verifies that a fresh
claim remains refused on stale evidence. Neither change relaxed the guard.

Ruff, formatting and Linux-targeted mypy were checked. No controlled benchmark,
live connectivity, canonical risk change, main change or promotion occurred.

## Remaining manual cases and limitations

- Unknown or conflicting durable state, invalid claim records and storage
  failures require retry or investigation; recovery must not infer absence.
- A lost recovery acknowledgement can mean either rollback (claim still
  pending) or successful fencing (claim absent). Reopening and repeating the
  scan resolves the observed durable state. A late admission stays fenced.
- Stale or unavailable account evidence may keep an account conservatively
  occupied after an absent claim is resolved. Fresh authoritative evidence is
  required before admitting new risk; recovery does not fabricate it.
- A committed, partially filled or protection-unresolved reservation remains
  occupied until canonical closure/reconciliation and explicit slot release.
- There is no background recovery scheduler, operator workflow, or guarantee
  of progress through indefinite lock contention or unavailable storage. A
  running admission can finish before recovery obtains the SQLite lock; recovery
  then retains its result rather than reclaiming its slot.
- Processes able to change the schema or claim records remain outside the
  cooperative-fixture guarantee. Physical durability, continuous monitoring,
  production enforcement and all original Phase 7.7 gates remain open.
