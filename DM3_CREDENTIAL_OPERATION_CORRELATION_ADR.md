# DM-3 credential operation correlation

Status: approved for DM-3 offline implementation by the owner after review
checkpoint `da7af6d`. Independent durable correlation review remains pending.

The management journal writes a claim before dispatch. The frozen credential
service allocates or derives its operation identity internally. A process can
exit after a metadata, provider or protection effect and before the management
journal records that identity. Account, purpose and time alone cannot identify
which operation took effect.

| Option | Capability | Limit |
|---|---|---|
| Server-allocated operation ID accepted by the shared service | The management claim can name the operation before dispatch. An authenticated shared caller supplies the ID and the service fences conflicting reuse. | An ID alone cannot establish whether execution started or what the provider did. |
| Durable reservation and lookup-only recovery | Shared authority persists the exact binding before effects and reports evidence for it after restart. A unique management correlation key survives loss of reservation acknowledgement. | Requires a shared interface and durable provider or protection evidence before asserting an outcome. |
| Existing fail-closed hold | The account remains held across requests, principals and restart. No operation is repeated automatically. | Without precise correlation, inspection cannot release the hold or classify the effect. |

The accepted design uses the server-owned management receipt ID. The shared
synthetic credential service validates the trusted context and persists a
binding to the issuer module, account, purpose, action, original reference,
expected version, reserved destination, and applicable protection evidence
identity and authority. The management receipt binds the requesting principal
and its scope. The reservation contains no credential secret.

Writes allocate a fresh destination. Replacement and rotation use the
reserved destination and an attempt-specific native ID with the existing
credential mutation claim. Revocation uses an attempt-specific native ID
and retains independent verification of ref-bound protection evidence.
Handover verifies the original rotation and protection evidence. The
confirmation fence and its exact management receipt ID are stored in one
credential metadata transaction before retirement.

Lookup reads the redacted durable result or an exact qualifying shared
milestone. Shared reconciliation can persist that evidence before management
atomically records the original receipt, publishes any recovered handle and
releases the account lane. A process exit between those commits is retryable
through lookup. The original receipt owner must present current original
command scope, operations read scope and credential recovery scope. Replaying
the initial request alone does not reconcile or execute it.

| Interruption | Recovery rule |
|---|---|
| After management claim, before shared reservation | Hold. This implementation has no authoritative absence certificate. |
| After reservation, before provider or protection effect | Inspect the exact reservation. A reservation alone is insufficient evidence of non-application. |
| During provider write or deletion, metadata update, replacement publication, or revocation protection | Hold unless authoritative evidence resolves the precise effect. For rotation, account separately for staging, handover and retirement. |
| After a known shared effect, before acknowledgement or management receipt commit | Read the precise durable outcome and reconcile the original receipt atomically with hold release. Recovery never dispatches the action. |
| After management receipt commit | Apply existing exact replay and current authorization rules. |

Legacy ambiguous operations remain held. Native provider qualification and
cross-store outcomes without a qualifying durable milestone remain open.
Historical baseline `5f6f411` is retained. The narrow shared delta adds the
offline reservation, passes preallocated destination and operation IDs
through the synthetic implementation, and adds an opt-in confirmation
correlation table. The existing shared service interface and legacy paths
remain available. See the [durable recovery report](DM3_DURABLE_RECOVERY_QUALIFICATION_REPORT.md).

The DM3-R06 correction binds dispatch to a single durable claim and the
exact authorization context. Credential creation and staging require a
fresh provider UUID and atomic create-only writes. Confirmation retains
the existing protection and retirement requirements. See the
[reservation correction report](DM3_CREDENTIAL_RESERVATION_CORRECTION_REPORT.md).
