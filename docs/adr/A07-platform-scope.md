# A07 — Platform and adapter scope

**Status** DIRECTION APPROVED — 2026-12-11; detailed acceptance and implementation gates pending

**Revision** 0.1, 2026-12-11

**Decision owner** Project owner, with product, execution and research review

## Context

C08–C12 and D06/D11/D16. Existing platform-specific code is uneven, with no runtime acceptance in Phase 0. [Pinned verification](../migration/12_phase_zero_verification.md)

## Proposed decision

- Use an offline fake broker first and keep tested capabilities separate for data access, compile, backtest, simulation and execution. Adapter contracts model identity, orders, fills and reconciliation without requiring a terminal.
- Consider MT5 first for a separately authorized demo with verified account/mode identities and tested protective controls. Canary remains demo-only absent separate live authorization. NT8 is deferred until core execution and research isolation are proven.
- Benchmark NautilusTrader and LEAN against shared immutable data, strategies and expected order/fill fixtures. Only compare supported semantics. Treat compile dependencies, data rights and local package availability as prerequisites.
- Keep native execution and tester permissions separate. Reuse platform-specific source only following licensing, code provenance and platform parity review.

## Alternatives considered

Parallel MT5/NT8 rollout increases coverage and platform coupling. Fake-broker-first clarifies acceptance contracts before choosing operational paths.

## Consequences and unresolved details

Platform-specific install and GUI behavior may impose test limitations. A benchmark winner for a research role need not be the execution adapter.

## Acceptance and owner approval

Approve offline contract suite, clean platform build provenance, operational separation and common replay evidence. Any real terminal, demo order, canary promotion or live review requires its own authorization.

Direction approved by owner on 2026-12-11. Detailed policy, acceptance evidence and dependent phase authorization remain pending. This record proposes the contract and acceptance evidence. It grants no implementation or trading authorization.
