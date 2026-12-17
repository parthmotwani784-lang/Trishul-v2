# Phase 8 SHIVA — offline execution foundation

Owner authorization: isolated simulated development only. This branch starts at
the frozen Phase 7.7 offline safety baseline `d0e09a95466cca389297d829a3ae05bd07c672e1`.
The A24 text is copied verbatim from frozen research commit
`16150c3154144ebf5f742bc2393002f19b0be392`; its production contract migration
and governance amendment remain pending. SHIVA consumes existing durable intents
and execution reports. Research and strategy runtimes do not authorize orders.

## Synthetic boundary and failure semantics

Only the exact built-in `SimulatedBroker` class can be supplied. No network,
broker library, terminal, real order or credential path exists. `Shiva` accepts
up to 100 account/intent keys and returns independent per-account outcomes. It
uses the existing Guardian ledger's locked transaction to verify the committed
reservation, outbox, policy proof, enrollment, checkpoint, exposure pair,
session fence, current Guardian state, shared peer freshness and expiries.
It records a unique durable claim and a portfolio-blocking uncertainty conflict
before calling the simulated broker. A second Guardian/fence check occurs before
the fixture effect. Protective actions remain on the existing independent
Guardian path and are not dispatched through SHIVA.

The simulated broker supports accepted, partial-fill, fill, cancel and reject
reports, preserves account-scoped idempotency and refuses invalid transitions.
Only exact evidence currently returned by the fixture adapter is applied by the
existing Risk Authority ledger. A committed or replayed report is followed by a
separate durable clearing transaction. If that clearing transaction is uncertain,
the uncertainty conflict remains until reconciliation; there is no automatic
resubmission. A lost acknowledgement is recovered only by looking up the original
fixture key. If the fixture process loses its in-memory evidence, the claim and
portfolio hold persist and require reviewed recovery. Repeated `submit` never
replays an effect. Different accounts have independent intents and outcomes;
shared portfolios still block on unresolved exposure.

Per-outcome monotonic durations cover claim, fixture invocation and ledger
reconciliation. They are instrumentation, not latency acceptance evidence.
The second Guardian check and fixture call are not an atomic transaction with a
real venue: a Guardian change can race the subsequent effect. This prototype
must not be adapted to real dispatch without a separately reviewed fencing and
authenticated broker protocol. Process-local fixture state is not a durable
broker or proof of real-world exactly-once delivery. A simulated order receipt
is not authenticated venue evidence.

## Mandatory production acceptance gates

1. P7.7 integrated performance and capacity acceptance remains mandatory,
   including eligible-offer denominators, single-account and 100-account p95,
   sustained Guardian protection and starvation. Earlier interim measurements
   failed or could not evaluate these targets. Offline Phase 8 development does
   not pass or waive them.
2. Legacy experimental terminal-review records require evidence-backed,
   independently reviewed migration and reconciliation; affected portfolios
   remain held. Mixed-version writers are prohibited. Verified backup, restore,
   crash and physical-durability qualification remain mandatory.
3. Authenticated broker/account/session identity, evidence custody, order and
   event namespaces, idempotency guarantees, non-atomic Guardian/dispatch
   races, unknown acknowledgements and venue-specific reconciliation require a
   reviewed production design, independent tests and explicit owner approval.
4. A24 production contracts and official governance amendments, production
   security, authorization, operational isolation and explicit broker/deployment
   permission remain open. No demo/live connection, real orders or automatic
   phase promotion follows from this offline branch.
