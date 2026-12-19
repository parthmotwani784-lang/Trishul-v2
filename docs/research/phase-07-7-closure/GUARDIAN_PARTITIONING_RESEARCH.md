# Phase 7.7 Guardian domains

The current design has a single canonical `GuardianLedger` and one physical SQLite writer. Guardian state and evidence heads are account-scoped. The ledger's portfolio membership defines shared exposure and exposure reconciliation for these fixtures. A baseline revision can still invalidate preparation across portfolios, and independent accounts still share queue and storage capacity.

The controlled probe used five accounts with either separate portfolios or one shared portfolio. With maintenance on the last independent account, the other four kept their cached state, revisions, exposure state and Guardian head. The two peer offers committed when one was deliberately submitted during a checkpoint publication gap and the other after maintenance. Under a shared portfolio, peer reservations and maintenance both invalidated prepared peer revisions. In the tested checkpoint gap the peer still committed. The focused, unforced benchmark also recorded shared portfolio `exposure_unreconciled` and `reconciliation_pending`; a single forced checkpoint gap represents one interleaving.

Design any logical grouping from verified shared dependencies. All accounts subject to the same enforced portfolio, firm, strategy, or global constraint require coordination for that constraint. Firm or strategy labels alone provide no independence guarantee. Preserve canonical Guardian evaluation and exact shared limits. Logical scheduling locality remains a hypothesis for reducing head-of-line blocking. It cannot provide parallel writes inside one SQLite database.

A follow-up comparison can separate independent domains by existing membership and keep one writer. Measure per-domain offer, maintenance and protection timing, cross-domain queue delay, exact liability, and recovery. Physical database partitioning is research-only. There is no measured capacity projection at 25, 50 or 100 accounts.

See the [controlled results](ROOT_CAUSE_REPORT.md) and [decisions for review](IMPLEMENTATION_SEQUENCE.md).
