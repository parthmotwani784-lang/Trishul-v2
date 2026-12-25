# SHIVA Configuration Interface (shared, dashboard-coordination contract)

Status: design only — Phase 1. This document defines the shared configuration
interface SHIVA consumes for broker-backed execution. It is intentionally
read-only with respect to the Dashboard Management workstream: SHIVA consumes
existing or approved shared contracts and does not create a SHIVA-specific
credential store, does not modify the dashboard worktree, and does not
authorize or submit broker orders.

## 1. Purpose

SHIVA must execute only appropriately authorized actions and must never
independently override Risk Authority, Guardian, account rules, or reservation
constraints. All execution-relevant configuration (account identity, broker
and platform assignment, server and terminal configuration, account
environment, connection permissions, execution enablement, symbol mappings,
validated execution settings, opaque credential references, configuration
version and freshness) is supplied through a shared configuration surface owned
and versioned by the Dashboard Management workstream, later coordinated with
this interface.

SHIVA's responsibilities are limited to:
- validating that a requested account is configured for execution in the
  target environment,
- rejecting execution when configuration is missing, stale, disabled, or
  read-only (investor password),
- redacting credential references in all logs, reports, and observability
  events,
- preserving unresolved execution outcomes and protective obligations across
  credential rotation and account disabling.

## 2. Shared configuration surface (consumed, not owned by SHIVA)

| Configuration item | Meaning for SHIVA | SHIVA behavior |
|---|---|---|
| Account identity and alias | Canonical account identifier plus human-readable alias | Correlate all durable operation identity, evidence, and notifications to the account; display alias only in non-audit observations |
| Broker and platform assignment | Which broker and platform (e.g. MT5) the account is assigned to | Route execution only to the assigned broker/platform adapter shim |
| Server and terminal configuration | Broker server address, terminal identifier, connection endpoint | Supply connection identity context to the adapter shim (offline substitute in Phase 1; no production transport) |
| Account environment | `offline`, `demo`, or `production` | Enforce SimulatedBroker-only / offline restriction throughout Phase 1; reject `demo` and `production` dispatch in Phase 1 |
| Connection permissions | Whether the account may connect, and in what mode | Reject submission when connection permission is absent or revoked |
| Execution enablement | Whether broker-backed execution is enabled for the account | New accounts default to execution disabled; reject submission when disabled |
| Symbol mappings | Canonical instrument_id ↔ broker symbol mapping | Reject or fail closed when a symbol mapping is absent or unvalidated |
| Validated execution settings | Allowed order types, quantities, price validation, slippage bounds | Validate typed operation parameters against settings; reject unsupported contracts (e.g. stop orders) |
| Opaque credential references | Non-reversible reference to credentials held by the dashboard/credential service | Carry the reference by handle only; never resolve, store, log, or expose passwords, investor passwords, API keys, or tokens |
| Configuration version and freshness | Version token and last-validated timestamp | Reject execution on stale or unknown configuration versions; require freshness check before dispatch |

## 3. Credential handling rules

- SHIVA does not create a credential store.
- SHIVA does not store or expose trading passwords, investor passwords, API keys, or tokens.
- Credential references are opaque handles; SHIVA passes them through without interpretation and redacts them in all diagnostic output.
- Investor-password connections remain read-only: they may supply market data and account observations but must never be used for order submission, modification, cancellation, or close.
- Credential rotation must preserve unresolved execution outcomes and protective obligations; rotation is not, by itself, a reconciliation event.
- Account disabling must preserve unresolved execution outcomes and protective obligations; disabled accounts reject new submissions but retain existing claims for reconciliation.

## 4. Default posture

- New accounts default to execution disabled.
- Execution enablement must be explicitly granted through the shared configuration surface before SHIVA accepts a submission for that account.
- The dashboard does not authorize or submit broker orders; it only publishes configuration and reads committed observations.

## 5. What SHIVA does NOT do (Phase 1 scope boundary)

- Does not authenticate to any broker or platform.
- Does not import or initialize production MT5 transport.
- Does not create, rotate, or resolve credentials.
- Does not modify the Dashboard Management worktree or its contracts.
- Does not wire a new dispatch path into the active SHIVA engine (`Shiva.submit`).
- Does not treat configuration presence as dispatch authority: `AdmissionProof.authorizes_dispatch` remains `False`; admission evidence is not broker dispatch authority.

## 6. Coordination note

This interface is documented here for later coordination with the Dashboard
Configuration and Management workstream. Neither workstream modifies the
other's frozen branch as part of Phase 1. SHIVA-side validation of this
configuration is exercised offline through synthetic substitutes only; no
broker connection, demo order, or live order is performed.
