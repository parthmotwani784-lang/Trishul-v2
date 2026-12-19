# Phase 7.7 read-only Guardian comparison

Use the existing Guardian read against a committed SQLite snapshot in a synthetic experiment. The [corrected driver](root_cause_experiments.py) reads Guardian and exposure state and checks the original evidence binding before and after the controlled mutation. It also evaluates a fresh fixture offer as a counterfactual and records the actual terminal reservation result on a separate store. The production path still uses transaction-time verification.

Record original and current checkpoint, feed and Guardian head digests, the fixture clock and the canonical read's reason. Treat a clear result as one predicate. The two-second clock control cleared Guardian against updated evidence, then failed exact reservation because the request still had an older snapshot. Aligning the snapshot alone surfaced the reviewed operational frame requirement.

Keep the original outcome for any comparison. Unknown inputs or uncertainty remain fail-closed. The shadow read confers no sizing, reservation, execution or protection authority. It does not change access to current evidence or the criteria for renewing it. Any runtime evidence substitution, retry policy or authorization change requires a separately reviewed decision.

[Observed outcomes](ROOT_CAUSE_REPORT.md) · [Decisions for owner review](IMPLEMENTATION_SEQUENCE.md)
