# Phase 0 closure package

**Prepared** 2026-12-11

**Gate** Pending owner review and explicit approval. Phase 1 remains unauthorized.

## Evidence and disposition

Both local reference HEADs match the audited pins, Trishul `ffa5c16afaa405b4d8b0b82f664d92a33c4bacea` and ROLEX `afd70cbd031de741c72e7cb04969a99904ffc0ca`. The second pass inspected revision-addressed blobs and confirmed 14 source findings. D09 and D13 remain partially verified. In addition to the original finding, the Stage 5 ROLEX loop adds position-based violations to a list while guarding emergency close with the earlier boolean from a check without open positions. Stage 6 and Stage 5 also differ in how they aggregate and compare floating loss. [Verification and regression cases](12_phase_zero_verification.md)

Correct sizing and routing, replay-safe account state, per-firm resets and floating limits, durable kill authority, authenticated boundaries and atomic reservations are the production migration prerequisites. Date overlap and strategy substitution block legacy validation evidence from being promoted. Tests need approved broker-style mock fixtures, rule provenance and later authorized platform evidence for valuation, account identity, broker timing, emergency handling and execution. This package contains test designs, no benchmark or platform results. [Original recommendations](11_phase_zero_recommendations.md)

## Blueprint resolutions proposed for owner ratification

| Topic | Resolution proposed | Source conflict or remaining evidence |
|---|---|---|
| XAUUSD display versus risk units | Display pip is $0.10. Broker tick size, point, tick value, currency, fees and price-distance calculations are independent. | The legacy gold calculation pairs 0.0001 distance units with monetary value documented per 0.01. This is an actual units mismatch (D03). The new display convention is presentation policy requiring fixtures, and does not replace instrument metadata. A03 owns approval. |
| Dispatch durability | Reservation, intent and outbox share one atomic transaction. Event uniqueness and idempotency enforce coherent retries and unknown-ACK recovery. | Legacy paths check and submit separately and share volatile state (D06/D10/D15). The blueprint's sequence did not define a storage boundary. A01 specifies the proposed transaction without asserting current implementation. |
| Account workload | Include 1, 5, 8, 10, 25, 32, 50 and 100 accounts in scaled runs. | Blueprint and roadmap list 1/5/10/25/50/100. P1 used 1/8/32. The union preserves both benchmark sets and changes no existing result. A09 remains pending. |
| Position workload | Use 0, 20 and 100 positions per account. | Consistent with P1. Benchmark protocol sets proposed repeatability and failure cases. No throughput or latency claim follows from workload size. |
| Canary scope | Restrict canary to an authorized demo environment until separately authorized for live. Treat offline paper and the demo broker as different capabilities. | An existing one-shot demo harness has demo checks, while the Trishul EA has an order path. Historical code or research approval grants no V2 broker authority. A05/A07 specify scope. |
| Licensing and behavior records | Every port records file/symbol provenance, right or license evidence, attribution/notice obligations, third-party and data scope, and behavioral differences including units, timing, risk and tests. | The historical matrix has no dedicated licensing or behavior-change fields. Create future port records per the migration policy. Candidate labels such as PORT provide prioritization only. |
| Legacy profitability | Treat historical result tables and approval cards as research leads. Require exact strategy identity, chronological data control, realistic engine assumptions and V2 approval evidence. | Legacy IS/OOS dates overlap in one path, with heuristic strategy substitution in others (D04/D05). Gate taxonomy and thresholds remain A06 owner decisions. |

No approved architecture was altered. The proposal set addresses the earlier ambiguities without changing the master blueprint or roadmap.

## Proposed architecture decision records

- [A01 Persistence and reservations](../adr/A01-persistence-and-reservations.md)
- [A02 Account-affine execution](../adr/A02-account-affine-execution.md)
- [A03 Versioned firm rules](../adr/A03-versioned-firm-rules.md)
- [A04 Account Guardian](../adr/A04-account-guardian.md)
- [A05 Security and environment promotion](../adr/A05-security-and-environment-promotion.md)
- [A06 Research and validation](../adr/A06-research-validation.md)
- [A07 Platform scope](../adr/A07-platform-scope.md)
- [A08 Immutable artifact approval](../adr/A08-immutable-artifact-approval.md)
- [A09 Performance and isolation](../adr/A09-performance-and-isolation.md)
- [A10 Brahma prediction policy](../adr/A10-brahma-prediction-policy.md)

All are PROPOSED. The owner must still decide store durability/exit criteria and contention handling, terminal fencing and host topology, exact firm policies and kill precedence, identity and environment authority, research thresholds and gate evidence, engine scope, approval/signing and rollback, measurement/SLOs, and Brahma's role. Decisions may be approved incrementally before the corresponding dependent work. Approval of a proposal provides no trading or phase authorization by itself.

## Source licensing observations

- The pinned Trishul root README calls the project proprietary at `README.md:253–255`. The LEAN bridge manifest declares MIT at `bridges/lean/pyproject.toml:7`. These observed statements have different scopes. No license-, copying-, notice- or copyright-named file was found by a path scan of the pinned tree. Obtain component-specific scope, permission and applicable notices before copying source.
- No license-, copying-, notice- or copyright-named file was found by a path scan of pinned ROLEX, and the selected Python/Markdown/TOML tracked text scan did not identify common grant or SPDX markers. Confirm the rights holder and migration permission before porting, including for Stage 6 position-sizing primitives and Stage 5 policy code.
- Verify data usage and redistribution, platform SDK terms, upstream templates, dependency notices, generated assets, archives and any third-party contribution or copied artifact before reuse. The audit inspected tracked paths and selected notices. It did not establish ownership, inspect archive rights or certify licenses. Until approval, use independent synthetic fixtures and source references for design discussion.

## Phase 1 handoff for review

The [foundation specification](../specifications/PHASE_01_FOUNDATION.md) proposes an importable offline Python package, dependency boundaries, pinned tooling, a deterministic inert harness, isolated CI, configuration/secret rules, structured logs, acceptance and a history-preserving rollback. Decide on physical package layout, Python patch, lock/build tools and runner targets before approving foundation implementation. The [benchmark protocol](../benchmarks/BENCHMARK_PROTOCOL.md) defines future work, fixture scope, invariants and metrics.

Before closing the Phase 0 gate, record owner acceptance of this closure, applicable ADRs and fixtures, review rights and source provenance for planned ports, assign owners to runtime validation gaps, and authorize a scoped Phase 1 task if desired. No gate approval or Phase 1 work is implied.
