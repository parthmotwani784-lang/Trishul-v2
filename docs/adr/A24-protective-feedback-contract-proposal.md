# A24 protective and feedback contract — approved offline direction

Status: owner approved on 2026-12-17 for additive, versioned contracts and
offline migration. Implementation and independent review remain pending. This
approval does not authorize live trading,
modify frozen engines, or waive any Phase 7.7 or SHIVA production gate.

The frozen V11 account signal includes stop, take, reference price, quantity,
source sequence and feature evidence. The existing execution TradeSignal and
OrderIntent do not preserve the protective prices. Discarding these fields
would change the approved strategy and could leave an unprotected position.
The current adapter therefore refuses these entries before risk or execution.
The strategy runtime also cannot safely recover position ownership from its
process-local feedback alone, so it refuses restart after journal recovery.

For review, propose an additive, versioned protection envelope binding the
immutable strategy version and configuration, account, source sequence,
feature digest, signal identity and expiry to exact decimal reference, stop,
take and proposed quantity. Risk Authority and Guardian must explicitly
validate it, and the approved protection must be durably linked atomically to
the existing reservation, intent and outbox. Broker/platform semantics and
confirmation of protective coverage require a separate production gate.

Propose an authenticated, durable, monotonically sequenced feedback journal
linking acknowledgements, fills, cancellations and reconciliation evidence to
the original account, intent and strategy version. Full-payload replay
conflicts, missing sequences and unknown acknowledgements must fail closed.
Recovery must replay durable evidence before any entry; existing positions
remain owned by their original version after revocation and upgrades. Protective
exits retain their independently authorized path. Mixed-version migration,
reviewer identity and evidence provenance require explicit acceptance.

Entry dispatch and recovered runtime remain disabled until the approved binding
and recovery are implemented and verified. Approval does not establish resource
isolation or production readiness.
