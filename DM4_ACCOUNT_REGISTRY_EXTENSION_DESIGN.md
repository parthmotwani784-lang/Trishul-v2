# DM-4 account registry extension proposal

**Status** Design for separate approval. The current workspace supports one
preprovisioned synthetic account with an authorized operator. It creates
configuration drafts and credential records, and does not enroll accounts.

## Reuse and ownership

| Responsibility | Reuse candidate and boundary |
|---|---|
| Identity and registration | Use `AccountIdentity` and its existing environment, broker, server and broker account ID tuple. A named registry authority allocates an immutable key and scoped handle before other effects. Existing account management writers coordinate reservations; they are not a registration or lifecycle API. |
| Alias and desired configuration | Reuse the normalization, unique checks and immutable versioned records in `ConfigurationStore`. Select one authority for alias reservations before building a directory; projections may copy state with versions for display but must never issue aliases. |
| Credential association | Use the shared credential metadata and service. Validate the credential's exact account, purpose, provider, active reference and version. Reuse the correlation reservation and original receipt lookup for effects. |
| Execution authority | Multi-account reservation and policy/risk authority paths own new-risk eligibility. Guardian and protection authorities own obligations. Use a reviewed lifecycle adapter for shared gates. Browser and configuration approval cannot confer readiness or execution. |
| Rules and strategy | Reuse RulesWatcher reviewed evidence, rule-policy revision/binding contracts and strategy identity/compatibility evidence. Evaluate against exact identity, policy version, strategy revision and freshness. |

## Proposed operations

1. **Register and find accounts.** Allocate a stable server key with a
   transactionally unique canonical tuple `(environment, broker, server,
   broker account ID)`. Preserve leading zeroes as characters. Define
   canonical broker/platform identifiers in the vetted catalog. Hold the
   normalized alias atomically with enrollment. Tombstone archived aliases
   indefinitely until an approved release policy. Provide an authorization-
   filtered bounded cursor projection with redacted aliases and opaque
   handles. Apply scope before filtering, paging or reporting counts.
2. **Edit desired configuration.** Authorize account, module, allowed fields
   and expected version, then use a frozen-store extension or named
   shared revision adapter approved by the owner. Create an immutable new
   desired version. The applied version advances only after the verified
   application delegate confirms the exact original operation. Identity,
   protected permission state and credential ownership do not move on edit.
3. **Associate a credential.** Stage the credential in the exact enrolled
   account scope before requesting an association with the target config
   version. Resolve the approved relationship model first because the
   frozen store limits records per account/module and the two DTO types
   are separate. Link by checked reference and version, preserve the
   old binding during continuation, and treat abandoned staged writes
   as separate authoritative records subject to protected retirement.
4. **Pause, resume, disable and archive.** Pause denies new risk and leaves
   separately authorized protective exits operating. Resume requires fresh
   scoped policy, credential, protection, readiness and reconciliation
   approval. Disable is a durable new-risk eligibility decision, distinct
   from revocation or archive. Archive requires positive authoritative
   clearance of open exposure and unresolved operations. Retain account
   key, credential/receipt history and alias reservation. Re-onboarding
   another identity never transfers any of these records.
5. **Assign policy and strategy.** Require exact current published rule
   revision and authorized account-specific amendment, version, source and
   reason. An override cannot loosen governing restrictions by itself.
   Bind strategy artifact/revision and compatibility verdict to current
   account, permissions and policy. Missing evidence blocks enablement.

## Persistence and restart

Use a durable management receipt and trusted registry intent before each
mutating step. An enrollment starts unavailable for execution, persists
identity/alias ownership, and exposes the account only through the authorized
projection. Credential, configuration and grants finish through named
durable steps with their own source of truth. A receipt can report partial
completion with the exact owned resources. Reserve before dispatch; after a
crash read the completed step by its original identifier. Do not assume any
distributed transaction or repeat a credential effect. Fence idempotency and
alias conflicts across processes. Do not compensate partial work by deleting
unknown credentials or releasing an alias while effects are uncertain.

## Approval and evidence

Owner approval must identify the registry, alias reservation, account
directory and lifecycle authorities, and define retention, adoption of
existing fixture identities, migration, authorization, receipt and read
projection contracts. Qualification needs concurrent enrollment, alias
normalization and tombstones, stale revisions, foreign account and purpose,
missing permissions, active protective obligations, none/partial/full
effects at every crash boundary, and observed recovery across restarts.
Production and release activation require separate review.
