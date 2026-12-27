# DM-4 remaining capabilities

| Gate | Current offline behavior | Approval or evidence needed |
|---|---|---|
| Registration and directory | Opt-in offline registration commits a separate owner-scoped receipt. Authorized search and bounded pagination read registered accounts. | Production enrollment, operator provisioning, registry adoption of operational data and runtime authority. |
| Alias and configuration editing | An applied configuration can be superseded with an authorized alias or grouping edit. The old applied version remains visible until a confirmed application. Alias history remains reserved. | Wider editable fields, advanced history, rollback and eventual explicit archive authority. |
| Account lifecycle | Registered accounts remain execution-disabled. | DM-6 pause/resume/disable/archive authorities and protection qualification. |
| Credential handling | DM-3 write-only staging and recovery are preserved. Registered credentials can bind only to their exact account, purpose, reference, credential version and desired configuration version. | Native custody, cross-restart provider availability, production protection and resolution of legacy ambiguous effects. |
| Rules and strategies | RulesWatcher-shaped fixture preview and unknown strategy compatibility. | Actual account bindings, overrides, assignments, evaluator freshness and production evidence. |
| History and recovery | Current authorized bounded audit, original receipt and recovery actions. | Historical projections, rollback, indexed receipt discovery when the locator is lost, and final DM-3 production recovery gates. |
| Browser deployment | Built assets and a test-only loopback host with a fixed allowlist. Browser smoke used a disposable trusted-key exception, while HTTPS contract tests verified chain and hostname behavior. | Independent review and explicit approval of an operational same-origin asset boundary, normal browser trust profile and operator provisioning. |

The [offline freeze report](DM4_OFFLINE_FREEZE_REPORT.md) records the
qualified synthetic scope and the DM4-R02 permission split. DM-6 lifecycle
and operational browser serving require separate approval.
See [authority and lifecycle](DM4_AUTHORITY_AND_LIFECYCLE_MATRIX.md).
