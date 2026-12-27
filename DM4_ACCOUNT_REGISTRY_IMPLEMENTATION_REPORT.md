# DM-4 offline account registry implementation

Local candidate `aa25643` extends the DM-4 workspace beyond preprovisioned
fixtures. The exact shared changes were recorded before implementation in
the [authority decision](DM4_ACCOUNT_REGISTRY_AUTHORITY_ADR.md). The normal
DM-3 route composition remains available. The opt-in registry uses the same
core sessions, command admission, configuration store and credential service.
It operates only in an exclusively owned disposable synthetic workspace.

| Capability | Implemented boundary |
|---|---|
| Register | Server-owned immutable account key and opaque handle. Identity, normalized alias, owner and original keyed receipt commit together. Registration is visible without a configuration and defaults to execution disabled. |
| Discover | Owner-scoped directory and account detail, alias prefix search and bounded cursor paging. Foreign handles and cursors do not reveal other accounts. |
| Onboard | The wizard commits offline registration before separate credential write, synthetic verification, configuration draft and association. The UI shows the three outcomes separately. |
| Associate credentials | The dispatcher and shared credential service verify account, module, purpose, full reference, credential version, provider availability and desired configuration version. Application requires an active version-bound association and an unheld credential lane. |
| Edit | An authorized edit of alias or operator grouping after an applied version uses the existing append-only supersede transition. New desired version, historical applied version, approvals and audit stay distinct. Alias ownership is reserved in that same transaction, and the new version needs fresh association and approval. |
| Recover | Registration is a single local transaction with original receipt lookup. DM-3 command effects retain independent receipts and holds. The browser no longer conflates credential and configuration operations. |

The registry reserves historical normalized aliases to the original
account. Explicit archive is gated; no route can release an alias. Old
fixture stores are deliberately not imported into the registry. Rule and
strategy assignments remain unavailable. A desired revision is limited to a
resolved applied configuration, and alias and grouping are the only
editable fields in this offline extension.

See [recovery correction](DM4_RECOVERY_CORRECTION_REPORT.md),
[qualification](DM4_ACCOUNT_REGISTRY_QUALIFICATION_REPORT.md) and the
[lifecycle and HTTPS decisions](DM4_AUTHORITY_AND_LIFECYCLE_MATRIX.md).
