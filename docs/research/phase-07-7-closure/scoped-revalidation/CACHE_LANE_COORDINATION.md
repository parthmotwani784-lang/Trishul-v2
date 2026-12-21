# Independent preparation cache lanes

The completed `e2ceee9` SQLite/PostgreSQL baseline comparison recorded 70/310
eligible refusals per backend and no complete waves. Those measured refusals
were predecessor, Guardian evidence and reconciliation outcomes. The data do
not establish that cache-lane contention caused any of those refusals.

The existing benchmark-only readiness arms used one `PreparedAccounts` cache
with eight nonblocking hashed refresh locks. Two unrelated accounts assigned to
the same lane could prevent one another from preparing. With notification
enabled the second account would wait for a publication signal or the 50 ms
fallback despite the first account being the only cause of contention.

The existing readiness arms now construct one capacity-one `PreparedAccounts`
instance per distinct offered account. Duplicate offers share the same cache;
independent accounts no longer share a refresh lock. Shared portfolio ordering,
canonical version checks, risk and Guardian authorization, original request,
deadlines, uncertainty fencing, protective writer and exact reservation are
unchanged. This is confined to `scripts/benchmark_p77_arms.py`; it does not
activate an admission mechanism in the canonical SQLite ledger.

The deterministic regression deliberately chooses two independent accounts
that collide under the former eight-lane hash, then holds the first account's
preparation. On the previous source the second never entered preparation before
release; on this change it prepares and commits first. Both original intents
subsequently reconcile on reopen, both plans are consumed and liabilities are
checked. The existing shared-portfolio, changed-evidence, Guardian-veto,
deadline, duplicate, unknown-acknowledgement, separate-process crash and
protective-action cases remain in the dependency suite.

This proves avoidance of the forced lane collision. It does not prove that the
previous benchmark's admission rate or latency improves, nor that prior
evidence-related refusals should become authorizations. No controlled timing
was run. The original 99%, singleton 20 ms, 100-account 500 ms, sustained
protection and physical durability gates remain open. Any activation of this
benchmark-only mechanism requires separate owner review.
