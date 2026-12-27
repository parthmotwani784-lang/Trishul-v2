# DM-4 offline registry authority decision

The owner approved the registry extension after checkpoint `002dd7a`.
This decision records the narrow shared changes before implementation.
The qualified DM-3 checkpoint and its regression suite remain historical
acceptance evidence.

## Ownership and persistence

An opt-in registry composition uses the existing exclusively owned
disposable management workspace. The account registry owns identity,
alias reservation and owner scope in additive, versioned tables in the
configuration database. The fixture-only DM-3 composition does not install
these tables or expose registry routes. No existing workspace is implicitly
adopted. Deployment or migration of operational data requires review.

A server-generated account key and opaque handle are distinct. Canonical
identity uses the existing AccountIdentity tuple. Allowlisted synthetic
broker and server IDs are normalized to the catalog, while account numbers
are string-valued digits and preserve leading zeroes. Alias uses the
existing lowercased normalized namespace. Both are unique transactionally.
Alias reservations are retained for all versions under the same immutable
owner, including after eventual archive. This conservative retention avoids
reassigning aliases that still identify historical versions.

Registration has no provider side effect. SQLite commits the account,
its owner, alias reservation and exact original keyed registration receipt
in one immediate transaction. An interruption before commit rolls back the
entire intent. After commit, the original receipt is looked up by authenticated
owner and UUIDv4 request key without replay. Existing DM-3 configuration
and credential mutations keep their independent durable claims and receipts.
Directory search and keyset pagination filter by owner first. Base principals
must hold the named registry scope. Account grants are derived at request
time from the currently authenticated base principal and durable ownership.
DM4-R02 distinguishes read, registration, configuration, credential,
approval, application and recovery capabilities. Registry read and ownership
confer no mutation permissions. Lifecycle authority stays gated.
See the [offline freeze report](DM4_OFFLINE_FREEZE_REPORT.md).

## Shared extension and configuration path

DM-3 route composition needs two overridable reads for scoped session
projection and account-handle lookup, plus an opt-in route factory.
The default composition preserves current behavior. The registry routes
use DM-3 cookie, CSRF, recent-authentication, dispatcher and journal
admission, and use current shared credential metadata and verification.
The existing configuration store remains the only version and approval
authority. The registry validates drafts against the exact registered
identity, alias and fixture catalog, and always fixes execution disabled.

The existing applied → superseded transition creates the next immutable
desired revision and preserves the prior applied version. Its version
insert triggers the registry alias check and assignment in the same
transaction. The new desired version follows the existing validation,
approval and application workflow. Editable fields are alias and
operator grouping; identity, execution, policy and protected properties
are immutable at this boundary. Registry revisions take the same
configuration lane and require exact ETag and desired-version preconditions.

Credential association binds a server-resolved handle, account, module,
purpose, full reference, credential version and desired configuration
version. Attachment checks current authoritative metadata and synthetic
provider availability under the command writer. It never resolves or
stores secret material. Stale, revoked, superseded or unavailable
credentials cannot validate a binding. A future revision can explicitly
carry the same credential forward after rechecking it. Credential and draft
mutations remain distinct from registration and association.

## Deferred authority

Pause, resume, disable and archive must use independently owned new-risk,
readiness and protection commands. Their contracts are proposed separately
for DM-6 because the offline registry has no verified runtime authority
that spans those effects. The operational same-origin asset boundary also
requires separate review. All runtime effects in this task remain synthetic.
