# DM-4 implementation plan and owner gate

**Status** Design only. Product implementation requires owner approval.

## Proposed sequence after approval

| Stage | Deliverable | Exit evidence |
|---|---|---|
| 1. Boundary and fixtures | Confirm delivery of management assets on the same origin, build a typed fixture catalog and explicit authorized account context, and map screen states to frozen v1 responses. | Verify fixtures contain no live targets or secrets. Contract tests match the existing DTOs and route shapes. Confirm no change to monitoring or the launcher. |
| 2. Wizard and detail | Build the nine-step wizard, known-account detail, disabled account draft submission, write-only credentials and synthetic verification, and rule/strategy evidence previews. | Wizard completes on an authorized fixture. Inspect network payloads and redaction. Unsupported catalog choices, cross-account handles and execution-enabled data are rejected. |
| 3. Review and recovery | Add version status, validation, approval and rejection, explicit application, owner receipt reads and recovery, limited audit and stale edit handling. | Run real HTTPS tests for positive and negative decisions, stale ETags, dropped responses, competing writers, exact receipt replay and unknown holds. Verify staged rotation and independent protection remain intact. |
| 4. Lifecycle and extension decision | Present clearly unavailable registration, directory, revision, account pause/resume/archive, prop rules/overrides and compatibility writes. Define exact authority contracts with their owners before any extension. | Approve account registry and lifecycle ownership, command schemas, authorization and audit projections, then qualify each additional surface independently. UI may show unavailable states while these gates are pending. |

No draft workflow combines credential mutation and account registration
into one apparent success. If a credential has already been written and
the wizard is cancelled, show its committed receipt when allowed and leave
the credential under the existing authorized lifecycle. Removal needs its
own protection decision. UI development must consume the existing clients
or small typed adapters and leave the shared credential/configuration
services as authoritative implementations. No new dependencies are approved
by this design.

## Acceptance matrix for later implementation

| Scenario | Required result |
|---|---|
| Nine-step keyboard and narrow-screen completion | Logical focus and accessible validation; successful synthetic draft remains disabled. |
| Change platform/broker/type | Dependent controls and incompatible verification clear; credentials never carry across identities. |
| Duplicate normalized alias or account tuple | Trusted boundary atomically commits one account when registry support exists; messages disclose no foreign identity. |
| Investor-only or unsupported permission data | Execution stays disabled. No authority is inferred from login success. |
| Conditional prop overrides and strategy binding | Preserve published lineage and governing units/rules. Unknown evidence blocks enablement. |
| Expired or replaced verifier, CSRF or missing scope | Requests fail closed and displayed actions refresh. TLS and separate browser cookies tested in the intended profile. |
| Partial onboarding and application acknowledgement loss | Exact receipt and hold remain visible across restart when authorized. Lookup only; no browser-driven redispatch. |
| Pause with protected exposure, resume with a hold, archive with open obligations | A separately approved pause fences new risk and preserves protective authority. Resume and archive are refused when required evidence is unresolved. |
| Audit and version projection | Preserve desired/applied labels, partial/offline indicators and exact redaction. Historical payload reads and rollback controls remain unavailable until approved. |
| Existing dashboard and launcher | Monitoring behavior remains read-only. Future launcher supervision uses its own readiness and control contract. |

## Owner decisions at this gate

1. Approve the design and choose whether the first implementation is limited
   to preprovisioned synthetic accounts or includes separately authorized
   registry and scoped directory API work.
2. Approve the account identity normalization and uniqueness scope, the
   post-archive alias reuse policy, and ownership of pause/resume/archive
   commands before those paths are implemented.
3. Decide the order of revision/projection, multi-resource registration,
   rules/strategy and browser asset-serving approvals. None is part of the
   frozen API today.

Stop here for DM-4 owner design approval. The package represents design
review evidence. It adds no UI code, service routes, database or launcher
changes and confers no permission to implement later phases.
