# Readiness notification experiment

The 2a54f9c comparison recorded 607 attempts in the ten-account independent
streaming cell and 94 pre-submission invalidations in the ten-account shared
cell. Each failed preparation slept one millisecond and then rebuilt the
projection. Shared reservations change the portfolio version, so subsequent
plans require a fresh witness. The raw samples establish these counts and
the increased writer and protective claim times. They do not separate the
cost of each cause inside the write transaction.

The new `notified` benchmark arm uses the existing streaming flow. Fixture
maintenance signals waiters after each durable publication. A generation
counter prevents a missed wakeup. A 50 ms fallback checks for changes outside
that fixture path and bounds missed notifications. The ledger remains
authoritative. The arm does not reuse a final authorization or retry a
Guardian refusal. The existing `streaming` arm remains available.

The readiness rows now preserve the original submission delay across a
pre-submission refresh, add preparation and waiting duration, and accumulate
attempt counts across the initial and refreshed plan. Existing writer queue,
SQLite acquisition, hold and commit measurements remain separately recorded.
These timings overlap their enclosing offer latency. Fine-grained
serialization timing remains available through the existing instrumented
profiler. The current counters do not attribute SQL or serialization costs to
individual successful admissions.

The [non-isolated diagnostic](notified-diagnostic.jsonl) used two five-account
trials per arm and portfolio. All offers committed in all four cells. In the
independent cohort, recorded preparation attempts fell from 65 to 13.
Aggregate wait time was 98.11 ms for streaming and 105.99 ms for notified.
In the shared cohort both arms recorded 11 attempts, while aggregate wait
was 2.60 and 62.89 ms respectively. These are small, dirty-worktree,
non-qualifying samples and include the earlier counter behavior for refreshed
plans. They do not establish a latency improvement. The notification fallback
can increase latency when no relevant publication notification arrives.

The notification fixture test publishes a real incomplete exposure pair,
signals completion and verifies original-request replay and exact liabilities.
Existing streaming tests cover lost acknowledgement, shared ordering,
Guardian veto and protective writer access. A separate-process crash and
sustained protective-starvation test for this arm remain open. Shared
incremental refresh and writer-side serialization optimization remain
unimplemented pending measured attribution.

Do not run controlled qualification until the new arm passes broader
correctness and the owner confirms another isolated window. Preserve all
original offer identities, maintenance inputs and eligibility denominators.
The original Phase 7.7 targets remain open.
