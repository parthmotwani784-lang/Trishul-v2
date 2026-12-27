# DM-6 decision record for the offline RulesWatcher delegate

Owner approval at `2eb9246d` selects the registration contract at
`7048651`. The management branch already carries its Source, WatchReview and
register semantics plus later watcher hardening. Reuse those contracts on
this branch and keep the later hardening.

- Add an opt-in, independently schema-versioned set of tables inside the
  shared DM-2 SQLite configuration database. Legacy account and credential
  writers never own the reserved module scope or access its records. Migrate
  transactionally after checking the base schema version. An unsupported
  extension version fails closed. No legacy row conversion or downgrade.
- The first discriminated module payload is disabled RulesWatcher Source
  registration. Its canonical scope binds system kind, module, policy-scope
  digest and server-owned source ID. Composition exposes one exact synthetic
  allowlist entry. Authoritative Source fields are server-built. The sole
  editable value sets the inert source freshness field. Budget preview stays
  preview-only. No worker, scheduling, fetch or publication capability.
- Approval is a durable independent reviewer decision bound to the exact
  immutable configuration version and digest. The proposer and reviewer
  must have distinct current identities. The live grants and epochs are
  rechecked at dispatch. The registry verifies its own WatchReview using
  scoped synthetic ActorScope entries. Runtime or external approval issuers
  require a further decision.
- Persist a server-owned application operation ID and bound WatchReview
  before dispatch. Use the watcher decision and source committed by
  WatchStore.register as positive evidence. Add a lookup that verifies both
  the original decision and registered artifact. Absence proves no outcome.
  Original recovery reads the owning store and completes the shared intent
  atomically with the applied pointer. An unresolved intent blocks new
  proposals, approvals and effects in the same canonical scope.
- Existing DM-3 sessions, explicit grants and HTTPS admission protect the
  opt-in fixture routes. The application intent is the original receipt
  for this scoped delegate. Bind it to the submitting actor, scope, version
  and payload. Legacy DM-3 receipt and configuration routes stay qualified
  in their existing scope. Fixture review may reopen through an exclusively
  owned disposable workspace. No concurrent management processes own it.
- Credential association, operational hosting, other delegate writes,
  production durability and runtime account lifecycle stay gated. Guardian,
  MAM, SHIVA and the protection path retain their existing boundaries.
