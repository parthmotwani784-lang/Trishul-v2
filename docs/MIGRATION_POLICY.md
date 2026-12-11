# Migration policy

Reference pins reported by Codex: Trishul `ffa5c16afaa405b4d8b0b82f664d92a33c4bacea` (master); ROLEX `afd70cbd031de741c72e7cb04969a99904ffc0ca` (master). Verify pins and licensing before porting. Never modify original repositories. Keep audit evidence under docs/migration unchanged.

Use file-level matrix classifications PORT, REFACTOR, MERGE, REBUILD, RETIRE, NEW, BENCHMARK. Each port records source repo/commit/path/symbol, destination, license, dependencies, defect IDs, behavior changes and acceptance tests. Preserve strategy semantics unless separately approved. No copying secrets, account data, generated binaries or unverified datasets.

| Candidate | Proposed treatment |
|---|---|
| ROLEX Stage 6 sizing | Port pure reference with verified broker valuation, fees and minimum-volume tests |
| ROLEX Stage 7b/9 time/account calculations | Refactor with canonical timezone-aware state |
| ROLEX Stage 5 RulesEngine/BehaviorGuard/account management | Refactor/merge into firm, risk and account modules |
| Trishul strategy arsenal/templates | Selective port/refactor with exact mapping and parity |
| Trishul research loops and ten-gate validation | Merge orchestration; rebuild provenance and approval |
| MetaEA/MT5/NT8 bridges | Rebuild authority/account routing/security; reuse proven adapter pieces |
| Vectorized/PropFirm300/LEAN/Nautilus | Benchmark and consolidate only proven capabilities |
| Dashboard, audit and rules watcher | Selective refactor; never bypass authority |
| Atomic reservation, durable reconciliation, guardian | New/rebuild where missing |

Block migration of known defects: tick math/minimum lot, XAUUSD units, IS/OOS leakage, hypothesis substitution, wrong account routing, duplicate deals, reset/DST, floating loss, inconsistent rules, insecure transport, volatile state and kill handling. Use docs/migration/05_verified_defect_register.md and 06_file_level_migration_matrix.csv as detailed evidence; verify before claiming fixed. Runtime behavior remains unproven until tested.
