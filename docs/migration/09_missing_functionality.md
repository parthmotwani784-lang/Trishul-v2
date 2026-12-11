# Missing functionality and integration gaps

A gap refers to the target end-to-end capability. The cited partial sources can seed later architecture if their acceptance cases pass.

| Target capability | Available evidence | Missing end-to-end behavior / proof |
|---|---|---|
| Trishul Control Plane · N08 | Trishul loops and dashboard APIs; ROLEX one-shot demo script | Capability-scoped service identities, supervised jobs, environment promotion, policy and health status, activation/revocation, demo-only defaults, operator signoff and recovery. |
| Vishnu Strategist, Research Factory and Validation Factory · C01/C02/C06/C07 | Trishul templating and validation; ROLEX experiments and signals | Typed hypothesis identity across all engines, forward-only event semantics, locked holdout and complete mandatory evidence. Separate research workers with read-only fixture datasets and restricted network. |
| Brahma Predictor · N01 | Regime heuristics in both repos | Versioned feature contracts, model lifecycle, calibration, data lineage, freshness, fallback/deny policy, train/holdout separation and reproducible inference. |
| Decision Engine · N02 | Existing strategy manager and route checks | Deterministic intent from strategy, context, policy and snapshot identity, with traceable rejections. Common typed entrypoint for adapters. |
| Shiva Execution Engine / Multi-Account Manager · N06 | Terminal-local MetaEA and ROLEX Stage 5 MT5 connector, router/account classes | Concurrent isolated terminal sessions, adapter leases, idempotent order intent, verified account routing, cancel/flatten latches and ambiguous outcome handling. |
| Account Guardian · N04/N07 | EA in-memory risk arrays, ROLEX daily/floating helpers | Durable per-account rule day, baseline, peak, account identity and kill state. Restore/reconcile before allocating risk. Stale data and policy uncertainty deny new risk. |
| Risk Authority / Portfolio Risk Manager · N03 | ROLEX Stage 6 risk calculations; Trishul portfolio simulation/optimizer | Atomic account and portfolio reservations, assignment and release, versioned exposure and portfolio caps, reconciliation of broker fills back into reservations. |
| Data Factory · C25 | Dukascopy/MT5 downloads, Parquet and CSV input, file adapters | Canonical quote/trade/closed-bar timestamps, instrument metadata from approved snapshots, gap/duplicate and clock checks, immutable datasets and explicit train/test access. |
| Firm Intelligence · C18/C19/N07 | Multiple YAML formats; watcher/diff and behavior rules | Versioned canonical learned/approved rules, firm-specific effective times and calendars, unit/basis migration, validated cash/equity inputs, stale rule policy and rollback. |
| Strategy Registry · N05 | Mutable proposal JSON, strategy cards and portfolio dirs | Signed/immutable content-addressed approvals, validation and data attestations, revocation, rollback and execution access policy. |
| Monitoring and Reconciliation / Dashboard · C21/C22/C23/N04 | Bridge health/alerts, Quant Dash, journal/reporting flows | Append-only normalized order/deal events, state replay, broker-watermark overlap, idempotency and cash-flow reconciliation, operator-visible stale/drift/kill states with scoped access. |
| MT5, NT8, NautilusTrader and LEAN adapters · C08–C12 | MT5 research and execution fragments, NT8 and LEAN research services, Nautilus prototype | Verified live-free adapter contract and parity fixtures. Separate execution from analyzer/compile capabilities. A deployable live NT8 adapter, portable Nautilus integration, and an assembled MQL-to-sidecar transport are unverified or absent in unpacked source. |

Proposed dependencies and gate sequence are in the [dependency map](04_dependency_map.md) and [recommendations](11_phase_zero_recommendations.md).
