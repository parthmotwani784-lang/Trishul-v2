# DM-4 account field inventory

Availability applies to the frozen offline API. Fields marked proposed
remain design inputs or synthetic fixture projections until the appropriate
contract and route are approved.

| Step | Field and classification | Source and validation | Availability |
|---|---|---|---|
| 1 | Platform, broker, server choice and account type | Typed fixture catalog keyed by platform, broker and account type. Each entry defines valid server IDs, auth purposes and required fields. Unknown combinations are unavailable. Catalog values are independent of real broker reachability. | Account draft accepts the four labels. Catalog discovery, product support and terminal paths are proposed. |
| 1 | Environment and investor-only flag | Environment is immutable identity. Frozen DTO accepts `demo` in an offline synthetic workspace. Investor-only is explicit and never grants execution. | Fixture only; live entry is gated. |
| 2 | Account number and optional login ID | Account number feeds `AccountIdentity.account_id`; preserve meaningful punctuation and zeroes per catalog. Login ID is separate, sensitive, and immutable after registration unless an authorized credential binding change is designed. | Draft supports both. Immutable registration and identity uniqueness are proposed registry behavior. |
| 2 | Alias, currency | Alias is required, display-readable, globally unique under existing trimmed/lowercase normalization. Currency is uppercase ISO 4217 in the form and confirmed by the owning contract for future registration. | Draft accepts values; alias revision and display projection are gated. |
| 2 | Account key and public handle | Durable key allocated by registry; opaque scoped handle returned by management. Neither is editable or derived from alias. | Fixtures supply handles; new allocation is proposed. |
| 3 | Credential purpose and write-only value | `CredentialPurpose` allowlist, one explicitly authorized purpose per command. Typical fixture fields are trading password or investor password. Catalog can describe API key, API secret, token or certificate input only where the exact storage/workflow is approved. | Synthetic credential write and redacted metadata. OAuth exchange, certificate upload and native custody are deferred. |
| 4 | Validation results, profile completeness, identity and alias conflicts | Client checks structure and conditional fields. Server validates the saved version; identity and alias collision authority belongs to the registry or configuration store. Mark draft validation unavailable until a draft exists. | Current draft validation; registry uniqueness is proposed. |
| 5 | Verification state and time | Credential handle, purpose, redacted current metadata/receipt and result. A fixture projection may display sample reachability outcomes clearly labelled as simulated. | Synthetic provider verification. Real identity, permission and connection verification deferred. |
| 6 | Classification, firm/program/phase, policy revision, rule mode | Reuse `AccountBinding`, `RuleRevision` and `PolicyRevision`. For evaluation/funded, require an applicable published revision with current scope. Personal account shows firm policy as not applicable. Show automatic/manual/hybrid source. | Fixture projection only. Binding and publication writes gated. |
| 6 | Account override proposal | Typed value and unit, underlying rule/revision, account binding, provenance, effective window and required approval. Preserve clock, drawdown basis and comparison operator from the shared contract. Unsupported, stale and conflicting entries remain unresolved. | Proposal design only. No policy mutation or operator override of an authoritative restriction. |
| 7 | Strategy identity, revision, compatibility and evidence | Reuse `StrategyIdentity` and `CompatibilityResult`; bind to account/policy revision. Present compatible, incompatible, unknown or stale with check details. | Synthetic projection only. Strategy assignment and compatibility service route gated. |
| 8 | Desired execution permission and effective protection | New account always disabled. Future enablement requires separate approval and authoritative account verification, policy, permissions and recovery state; show protective obligations independently. | Frozen account write accepts only disabled. Pause, resume and permission changes gated. |
| 9 | Draft and approval summary | Server handle, lifecycle state, desired/applied version numbers, approval result, ETag, receipt and recovery marker. Show applied version as absent until confirmed; use identifiers supplied by the API. | Current configuration and owner receipts. Historical payloads/rollback unavailable. |

Changing platform or broker clears incompatible server, account-type and auth
selections and invalidates dependent validation and verification. Saved
credentials remain separately managed resources. Changing account identity
after a credential write never transfers its handle to another account.
Secret values never appear in summary or review fields.
