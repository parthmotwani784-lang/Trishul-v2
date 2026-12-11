# A01 — Persistence and transactional risk

**Status** DIRECTION APPROVED — 2026-12-11; detailed acceptance and implementation gates pending

**Revision** 0.1, 2026-12-11

**Decision owner** Project owner, with risk and architecture review

## Context

D07/D08/D10/D15. Existing EA/bridge risk state is volatile. Stage 6 sizing is a pure calculation candidate with no shared reservation transaction. [Pinned verification](../migration/12_phase_zero_verification.md)

## Proposed decision

- Use SQLite as the initial local ledger candidate. A single transaction validates the current account and shared portfolio headroom, applies the reservation and persists its order intent and outbox record. The commitment of all three records is the dispatch authorization boundary.
- Key intents by environment, account and client intent identity, and bind the idempotency key to a payload digest. Identical repeats return the prior outcome. Conflicting payloads with the same key are denied and audited. Scope broker event uniqueness by environment, broker/server, account and broker event identity.
- Use versioned account/portfolio state and a bounded contention policy. Re-read state inside the write boundary and treat timeouts or uncertain commits as unresolved. Dispatch only committed intents carrying the current terminal fencing token.
- Persist the rule day, relevant baselines and high water, kill latch, unresolved reservations, applied broker events and recovery checkpoint. Partial fill converts reserved capacity into open exposure transactionally. Confirmed cancellation releases only unsettled capacity. Unknown ACK retains exposure pending reconciliation.
- Evaluate PostgreSQL if representative benchmarks fail agreed contention/recovery requirements or approved deployment requires multiple hosts. Retain semantic invariants across stores and validate migration from a replayed snapshot and the append-only record.

## Alternatives considered

In-memory state or a separate queue write is simpler but cannot provide the requested failure boundary. PostgreSQL upfront adds operation and deployment scope before evidence justifies it.

## Consequences and unresolved details

Persistent writes and shared budgets add contention. Adapters still have ambiguous external outcomes. Define durability profile, writer strategy, ledger clock and data retention before implementation.

## Acceptance and owner approval

Crash before/after commit and after submit, forced contention on two accounts, duplicate outbox delivery, event replay, partial fill and confirmed versus ambiguous cancellation. Approve durability and headroom conservation before store selection. P1–P3 apply.

Direction approved by owner on 2026-12-11. Detailed policy, acceptance evidence and dependent phase authorization remain pending. This record proposes the contract and acceptance evidence. It grants no implementation or trading authorization.
