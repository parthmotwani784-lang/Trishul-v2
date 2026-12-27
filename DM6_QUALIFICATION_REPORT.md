# DM-6 offline qualification report

Qualified source checkpoint `2006911dcc6364ccff7b4a9a33e25f4f7b90cc9c`.
The qualification used CPython 3.14.11 on Windows, a clean committed
candidate, disposable SQLite fixtures and a locked noneditable wheel
environment. No active datastore was used.

| Check | Result |
|---|---|
| Source | 700 passed, including all 638 frozen DM-5 source case IDs, 50 existing RulesWatcher cases and 12 new DM-6 cases. |
| Wheel | 702 passed, including the same 700 behavioral cases and two installed-wheel import probes. |
| Browser | Installed-wheel Chromium checks passed for the DM-6 synthetic proposal, distinct approval, application, original receipt verification, disabled source projection, budget preview and reload. The DM-5 module browser scenario also passed. |
| Static checks | Strict mypy passed for 157 source files. Ruff passed for product and qualified test paths, and formatting passed for all 12 changed Python files. |
| Package integrity | Locked export matched the prior hashed dependency requirements. All 25 bundle hashes and licenses verified. The candidate was installed by hash. The isolated interpreter matched the installed DM-6 module bytes to the wheel. Package compatibility passed. |
| Reproducibility | Two wheel builds produced SHA-256 `948d177f9383b4632566741162aedc49cc8d0ee7b392f0160b8e65b7d7bbd8a3`. |
| Source lineage | Syntax trees for Source, WatchReview and WatchStore.register match RulesWatcher `7048651`. Earlier qualification commits remain ancestors. The dependency lock and credential/dashboard product directories were unchanged since the DM-5 freeze. |

## Recovery and authorization evidence

| Scenario | Observed outcome |
|---|---|
| Exit after intent insert before SQLite commit | The uncommitted reservation rolled back. No receipt, hold or watcher effect appeared. |
| Exit after intent commit before registration | The original operation remained held. Recovery and repeated apply performed no source mutation. |
| Exit after watcher writes before watcher commit | No durable watcher decision established the original effect. The scope stayed held. |
| Exit after watcher commit before shared applied commit | Exact original lookup completed the shared applied pointer and receipt after restart. |
| Exit after shared applied commit before acknowledgement | The original receipt survived. Recovery returned its evidence without dispatch. |
| Same source artifact registered under another operation | The original receipt stayed unknown and the applied version stayed unset. |
| Concurrent application requests | Both returned the same original operation identity. One WatchStore registration occurred. |
| Permission, scope and stale evidence | Foreign and withdrawn grants, wrong source scope, cross-actor receipts, stale desired versions/digests, self-approval, expired reviews, rejected reviews and mismatched reviewer epochs were denied. |
| Transactional migration and history | Failed extension DDL rolled back and an unknown extension version was refused. Earlier version snapshots remained readable after later revisions. The watcher source revision advanced from its own applied predecessor. |

Source and wheel logs, import provenance, checksums and browser screenshots
are in `.foundation/dm6-implementation-review/TRISHUL_V2_DM6_Implementation_Review.zip`.
Recovery testing covered process exit and reopen against synthetic fixtures.
The [remaining delegate matrix](DM6_REMAINING_DELEGATE_MATRIX.md) records
later gates for production durability, multi-host coordination, terminal
negative evidence, native credentials, runtime lifecycle and serving.
Stop at independent DM-6 offline implementation review.
