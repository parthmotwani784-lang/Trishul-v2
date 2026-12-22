# Follow-up at 23c8ffd

The retained async-refresh comparison contained one shared refusal in each of
the notified and incremental arms. Both affected the first account, reached
locked canonical recalculation and returned `reconciliation_pending`. Their
maintenance reports show committed checkpoint, both exposure feeds and
Guardian publication, while protective actions committed and reconciled.
The records do not locate the refusal precisely between publication commits.
Streaming admitted both corresponding originals in this small sample. The
evidence does not establish a semantic or economic difference.

Account membership is pinned by the existing ledger. Its registration path
returns `account_already_pinned` for a changed portfolio. A deterministic
concurrent registration probe confirmed that the old portfolio persisted and
neither notification domain advanced. This is not a test of an actual
membership transfer, which the existing registration contract does not expose.
The prior and new portfolio wakeup behavior during a successful transfer
therefore remains unverified. The 50 ms fallback remains necessary for missed
signals, unknown outcomes and any external mutation.

Separate-process pre-commit and post-commit crashes now cover incremental
alongside streaming and notified. The original request was absent before
commit and replayed after commit, with exact liability checks on reopen.
The existing synthetic lost-acknowledgement and shared-capacity tests remain
applicable. These fixtures do not establish physical storage durability.

The finite protective queue fixture now runs ten actions per arm alongside an
admission and records queue waits and deadline outcomes. One non-isolated
run observed maximum queue waits of 238.73 ms streaming, 213.73 ms notified
and 258.49 ms incremental, with zero observed deadline misses. These are
diagnostic queue measurements, not an uninterrupted starvation bound.

The [singleton profile](singleton-five-arm-profile.jsonl) ran two synthetic
repetitions per arm with instrumentation enabled on a shared host. Baseline,
scoped and the three experimental arms recorded 164, 159 and 154 SELECT calls
per repetition respectively. Offer-to-commit samples ranged from 59.60 to
141.15 ms across arms. Profiler overhead and the two-sample non-isolated
design prevent an attribution of the singleton latency gap or selection of a
fast path.

For the prepared 25-cell comparison use the command in
[READINESS_PROTOTYPE.md](READINESS_PROTOTYPE.md), replacing the arm list with
`@('baseline','scoped','streaming','notified','incremental')`. It retains
the five cohorts and ten fresh-store repetitions per cell. Verify the clean
source, fixture, runtime, lockfile and host after a new owner-confirmed
isolated window. Preserve every output, checksum, error and interrupted
attempt. Compare original offer and maintenance inputs before interpreting
latency. Further protective-starvation, actual membership migration and
full capacity qualification remain open.
