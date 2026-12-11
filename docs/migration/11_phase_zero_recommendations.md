# Phase 0 recommendations

## Migration gates

1. **Review and authorize the next phase.** Resolve the ledger, terminal topology, firm rule semantics, security and experiment-governance decisions. Pin both source commits and acceptance fixtures. Agree on test and demonstration scope before running any platform-dependent workflow.
2. **Establish a pure risk and state model.** Start with the bounded ROLEX Stage 6 sizing functions and aware time helpers. Require golden broker metadata fixtures, explicit FX and metals units, cost-aware round-down or rejection, durable account state, isolated account identity, atomic shared reservations and an independently operated kill latch. D01–D03 and D06–D16 are relevant.
3. **Fix research provenance before migration of approval decisions.** Consolidate the typed generator and gate entrypoints, declare unsupported strategy mappings explicitly, freeze temporal inputs and require reproducible order and fill traces. Treat legacy cards and profitability claims as historical artifacts. D04 and D05 block promotion of research output.
4. **Verify reconciliation and secure execution offline.** Use fake terminals and immutable broker fixtures for replay, duplicate close, partial fill, disconnect, stale state, wrong terminal and kill recovery. Restrict operators, research jobs and adapter capabilities. Validate that cold-path stress cannot consume critical execution resources. Use the failure cases and benchmarks in reports 05, 07 and 08.
5. **Build a separately approved demo plan after offline gates pass.** Require a verified demo account and bounded permissions, kill/cancel evidence, synthetic and recorded-feed fallback, restart rehearsal and an explicit operator. Platform compilation, real demo orders and live enablement each require distinct authorization and evidence.
6. **Migrate optional engines incrementally.** Benchmark causal ICT/SMC, vectorized, prop rules, MT5 tester and LEAN on the same immutable data and semantics. Assess Nautilus portability and constrain NT8 GUI automation to isolated research. Keep only engine capabilities that pass parity, security and operational gates.

## Candidate priorities

| Sequence | Treatment | Acceptance evidence |
|---|---|---|
| First | Port ROLEX Stage 6 sizing and Stage 7b/9 time conversions. Refactor ROLEX Stage 5 rule/BehaviorGuard concepts and merge Trishul and ROLEX normalized rule inputs. | Required instrument and calendar fixtures, exact risk caps, floating breaches, effective versions, crash/replay and no leakage of current or prior account state between identities. |
| First | Rebuild account-affine execution authority, reservations, journal/clock state and MetaEA control-plane transport. Establish the artifact and reconciliation boundaries. | Authentication and wrong-account denial, deterministic transaction replay, source-to-broker record identity, failure-injection and restart tests. |
| Next | Consolidate Trishul research/validation, preserve limited parser/UI/audit code where suitable, and benchmark ROLEX experiments, Trishul vectorization and adapter candidates. | Exact hypothesis mapping, holdout isolation, complete evidence, deterministic order data and reproducible performance comparisons. |
| Later | Retire obsolete direct-run probes, duplicate stage snapshots and prebuilt runtime artifacts in the V2 design. Keep the original source references intact. | Evidence provenance preserved and replacement source/components trace back to pinned artifacts and acceptance tests. |

Phase 0 is a static audit. The migration actions and sequencing are proposed. Authorization of follow-on implementation and any trading-platform use remains pending review.
