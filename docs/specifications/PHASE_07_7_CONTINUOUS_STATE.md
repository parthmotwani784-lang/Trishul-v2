# P7.7 continuous risk coordination

The offline `ContinuousRisk` entry point connects bounded account
registration, durable input processing, versioned state and independent
portfolio allocation. A single nonblocking coordinator serializes calls
through one instance. Calls that cannot acquire its lock return a known
busy result and create no queued work. The registration limit is 100.

Equity, exposure, Guardian and execution observations pass through the
existing authoritative ledger. After a known result the owner rebuilds
its account projection from committed checkpoint, reviewed policy,
verified exposure, liability and session data. Feed sequence and gap
rules remain in the ledger and are never sampled away. An uncertain
mutation leaves the in-process coordinator unable to authorize risk.

Snapshots are immutable and include account identity, scoped account,
portfolio and baseline versions, checkpoint and Guardian digests, and
validity times. A read compares those versions and Guardian evidence
against the same committed checkpoint and exposure references. An
external writer can invalidate a snapshot. Each admission checks the
current durable authority again and the existing Guardian guard
verifies session, quote, policy, time and portfolio peer evidence inside
the atomic reservation transaction.

A wave is ordered by portfolio and account, with one durable transaction
and explicit outcome per account. A failed account does not erase a
known prior result. A commit with an unknown acknowledgement stops
further admissions until the original request is reconciled. A
replayed reconciliation contains no executable intent. The original
collective batch and P7.5 evaluator remain available.

A fresh coordinator starts empty and registers accounts by rebuilding
from committed evidence. RAM state does not recover an unrecorded
lost acknowledgement across a process crash. The caller must retain
and reconcile uncertain original requests during restart. Uncertain
non-admission mutations block this instance and require authoritative
reconciliation outside this component. This component does not claim
global arbitration across multiple coordinator instances. SQLite's
transactional checks remain authoritative for independent writers.

Tests cover policy modes and news against the accepted evaluator,
checkpoint and exposure updates, sequence gaps, stale versions,
restart, Guardian kill, shared budget conservation, bounded capacity,
busy refusal and a lost commit acknowledgement. The dedicated writer,
protective queue under sustained load, WAL FULL trial, long recovery
and controlled performance comparison remain separate P7.7 work.
No production or Phase 8 authorization follows from these tests.
