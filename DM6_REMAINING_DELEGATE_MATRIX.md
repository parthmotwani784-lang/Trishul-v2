# DM-6 remaining delegate matrix

This matrix records the independently reviewable offline implementation
boundary. The [source-backed authority audit](DM6_AUTHORITY_REUSE_MATRIX.md)
pins the owning workstreams. Module capabilities must be approved and
qualified individually.

| Module or boundary | Available within this delivery | Remaining authority or evidence |
|---|---|---|
| RulesWatcher | Scoped, disabled synthetic source registration through Source, WatchReview and WatchStore.register. Desired/applied and exact immutable version projections, reviewer decisions and original receipt recovery. Budget is a pure preview. | Budget writer and live policy inputs, worker, fetching, scheduling, source rights and publication require separate authority and evidence. No terminal negative evidence is provided by the delegate. |
| MAM | Existing DM-5 account version and audit view. | Immutable registry-to-runtime account mapping, scoped profile command receipts and safe runtime lease transitions. |
| Risk Authority | Existing DM-5 views and pure previews. | Select compatible ledger lineage, use owner-issued revisions and qualify all new-risk admission and dispatch fences. No dashboard risk mutations. |
| Guardian | Existing DM-5 view and pure preview. | Reviewed policy delegate, current scope and predecessor proof. Protective lease and obligation preservation under every lifecycle race. |
| SHIVA | Existing DM-5 view. | Redacted authority projections and original execution reconciliation require a scoped adapter. Dispatch and reconciliation remain owned by SHIVA. |
| Data Factory | Existing DM-5 view. | Approved dataset evidence/manifest projection. Data ingest and publication stay with the catalog owner. |
| Night Backtester | Existing DM-5 view and preview. | Scoped status and durable scheduler configuration/effect contract. Job dispatch and research remain gated. |
| Notifications | Existing DM-5 view and routing policy preview. | Durable typed policy versions and original-effect lookup. Recipients, test deliveries and provider operation remain gated. |
| BRAHMA | Existing DM-5 view and preview. | Redacted readiness projection and named durable configuration writer. No feeds or prediction activation. |
| VISHNU | Existing DM-5 view. | Approved strategy provenance projections and A24 handover. No dashboard strategy approval or execution. |
| Prop Firm Simulator | Existing DM-5 view. | Simulator state and checkpoint controls require separate authority. Simulator lifecycle cannot affect MAM or Risk Authority. |
| Credentials | Existing DM-1 through DM-4 protections and scoped association. The new source variant has no credential field. | Native-provider qualification, reviewed per-module purpose binding and credential handover before any credential-bearing delegate. |
| Pause, resume, disable, archive | Runtime commands stay unavailable. | Phase 7.7, Guardian and SHIVA integration and independent protective-path qualification. Prove fence propagation, safe dispatch races and durable obligation reconciliation. |
| Hosting and launcher | Disposable authenticated HTTPS fixture only. | Separate approvals for same-origin operational serving, process isolation and launcher integration. |

Independent DM-6 offline implementation review is the next gate.
