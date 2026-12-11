# TRISHUL V2 Phase 0 audit summary

**Audit date** 2026-12-11, Asia/Calcutta

**Disposition** Static audit complete. Migration, production implementation and platform execution await review and approval.

## Decisions the audit supports

- **Rebuild the execution authority before considering a demo.** MetaEA can select a different account ID while sizing and submitting against its attached terminal. Kill handling, bridge trust, duplicate deals and in-memory risk state make execution and restart recovery unsafe to inherit as a unit. No atomic risk reservation contract was found. See D06–D15.
- **Use ROLEX Stage 6 as the position-sizing reference.** Tick size/value arithmetic and rejection below broker minimum are explicit in the pure risk core. Trishul EA, bridge and backtester paths disagree on units and minimum policy. Verify broker-side valuation, symbol metadata, currency and fees before accepting the port. See D01–D03.
- **Rebuild validation and artifact approval.** One Trishul path includes the full configured holdout in its in-sample dates. Other paths substitute strategies when translating hypotheses. Preserve useful orchestration but require reproducible strategy identity, locked chronological data and immutable approval. See D04–D05.
- **Make daily/floating rules and reconciliation prerequisites.** Terminal calendar resets, host-local snapshots, floating-loss policy gaps, mutable YAML and duplicate close processing create divergent account decisions. Use a durable per-account ledger, versioned rule semantics and broker-deal replay. See D07–D15.
- **Compare engine implementations on common fixtures.** Reuse selected Trishul research, reporting and adapter boundaries and selected ROLEX primitives. Require comparable timing, costs, signals and fills before judging performance. No timings or throughput values were measured.

## Source identity and unchanged verification

| Repository | Local branch and commit | Tracked files | Before/after |
|---|---|---:|---|
| Trishul | `master` tracking `origin/master`, `ffa5c16afaa405b4d8b0b82f664d92a33c4bacea` | 677 | Same HEAD and clean status |
| ROLEX | `master` tracking `origin/master`, `afd70cbd031de741c72e7cb04969a99904ffc0ca` | 693 | Same HEAD and clean status |

Local Git remote configurations match the named references. There was no fetch or remote history comparison. Git status was read with optional writes disabled. Before/after recursive fingerprints, excluding each `.git` directory, matched across relative paths and file contents. Git reported no ignored or untracked files.

| Checkout | File count | Bytes | Tree fingerprint |
|---|---:|---:|---|
| Trishul | 677 | 173,317,081 | `5dbc1f16acbaa350a347b09c2fcd433a16b91933e414facf0bd4eca5e4d2bbc5` |
| ROLEX | 693 | 132,275,904 | `86184bf8e30b1c56619d65201ac8a939a3dfdd4264a9b8724e9069bfd1d86e72` |

Only the V2 migration reports were created. No source checkout changes, dependency installs, commits, pushes, merges, source script runs, platform connections or trades occurred.

## Verified evidence and inspection limits

- **Static findings.** The defect register has 14 VERIFIED findings and two PARTIALLY VERIFIED findings (D09 timezone/DST and D13 floating drawdown coverage). Scoped corrections exist in ROLEX Stage 6 rounding and tick math and the causal Engine 6 pivot/POI timing path. They do not resolve the cross-repository issues.
- **Runtime confirmation pending.** Broker valuation, terminal and account affinity, replay and duplicate behavior with broker event shapes, calendar/DST, restart, risk concurrency and kill recovery, bridge exposure and permissions, and every engine build/latency remain unmeasured. Named tests, smoke scripts and stored results establish source evidence only.
- **Incomplete or inaccessible evidence.** All 1,370 checkout files were readable for hashing. Targeted source/metadata analysis did not decompile binaries, inspect 7z archive internals, or inspect the historical Git object store for secrets. ZIP listings were examined without extraction. File locations established data presence; dataset licensing, integrity, completeness and historical experiment provenance require separate review. The Nautilus strategy imports/configs point outside the checkout. Terminal installations, actual deployment settings, live accounts, external rules sources and CI run logs were outside scope. No MQL transport definition was found in unpacked tracked MQL sources.
- **Matrix verification.** 85 rows and 14 columns. Each sourced file path was checked against the relevant checkout. Eight NEW entries intentionally have no source checkout, commit, file or symbol. Actions include 6 PORT, 33 REFACTOR, 13 MERGE, 8 REBUILD, 8 RETIRE, 8 NEW and 9 BENCHMARK.

## Human approvals outstanding

Approve the transactional ledger and adapter topology, per-firm drawdown and cutoff semantics, kill/recovery policy, authentication and demo permission model, canonical gates and holdout governance, initial platform scope, artifact/rule approval, service objectives and predictor role. See [open architecture decisions](10_open_architecture_decisions.md).

## Reports

- [00_audit_summary.md](00_audit_summary.md)
- [01_trishul_inventory.md](01_trishul_inventory.md)
- [02_rolex_inventory.md](02_rolex_inventory.md)
- [03_component_comparison.md](03_component_comparison.md)
- [04_dependency_map.md](04_dependency_map.md)
- [05_verified_defect_register.md](05_verified_defect_register.md)
- [06_file_level_migration_matrix.csv](06_file_level_migration_matrix.csv)
- [07_performance_review.md](07_performance_review.md)
- [08_security_review.md](08_security_review.md)
- [09_missing_functionality.md](09_missing_functionality.md)
- [10_open_architecture_decisions.md](10_open_architecture_decisions.md)
- [11_phase_zero_recommendations.md](11_phase_zero_recommendations.md)
