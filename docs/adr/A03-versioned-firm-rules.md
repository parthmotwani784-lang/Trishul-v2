# A03 — Versioned firm rules and instrument units

**Status** DIRECTION APPROVED — 2026-12-11; detailed acceptance and implementation gates pending

**Revision** 0.1, 2026-12-11

**Decision owner** Project owner, with risk and firm policy review

## Context

D01–D03/D08/D09/D13/D14. ROLEX and Trishul disagree on rule schema, reset inputs and loss basis. [Pinned verification](../migration/12_phase_zero_verification.md)

## Proposed decision

- Publish a canonical immutable rule revision per verified firm/program/phase and pin the effective revision to each account and decision. Specify effective intervals, provenance, explicit disabled values and required inputs. Reject new risk for missing mandatory rules.
- Represent daily, overall, static, intraday trailing, end-of-day trailing and floating bases explicitly. Define amount or percentage units, inclusive thresholds, baseline inputs, quote source, net/gross scope, fees, cash flows and treatment of stale equity for each rule.
- Compute the firm day using aware event times, a versioned IANA zone and local cutoff policy including DST folds and gaps. Persist boundary snapshots and assign delayed events to their applicable interval. Separate live rule-change approval from scraping and discovery.
- Use $0.10 as the proposed XAUUSD display pip. Keep display units separate from broker tick size, point size, side-specific tick value, account-currency conversion and fees. Use synthetic specs and rule fixtures until authorized sources are confirmed.

## Alternatives considered

Fixed UTC reset may suit a verified fixed-UTC program. A universal reset or one inferred rule schema causes the differences documented in D08/D09/D14.

## Consequences and unresolved details

Policy quality depends on approval, provenance and clock data. Version activation and day boundaries need a deterministic rule for simultaneous updates.

## Acceptance and owner approval

Golden instrument and cutoff fixtures, DST fold/gap and boundary replay, stale input denial, equality, cash flows and independent accounts. Risk owner approves exact rule basis, timeline and XAUUSD display contract.

Direction approved by owner on 2026-12-11. Detailed policy, acceptance evidence and dependent phase authorization remain pending. This record proposes the contract and acceptance evidence. It grants no implementation or trading authorization.
