# DM-6 offline implementation report

The [approved implementation decision](DM6_RULESWATCHER_AUTHORITY_ADR.md)
narrows the [design](DM6_ARCHITECTURE.md) at `2eb9246d` to one synthetic
RulesWatcher source. The source implementation is `e9e7772` and the
qualification checkpoint is `2006911`. DM-5 remains frozen at `227ecfe`
with implementation `e3b50eb`. The prior DM-1 through DM-4 checkpoints
remain in the branch history.

## Scope and operation

The opt-in HTTPS profile uses DM-3 sessions, explicit scopes and same-origin
admission inside an exclusively owned disposable workspace. A versioned
DM-2 extension migrates transactionally inside the configuration database
and owns the canonical RulesWatcher system scope. Existing account and
credential configurations retain their existing storage and contracts.
Immutable typed snapshots store the disabled Source with its canonical
digest. A desired version can advance independently of the last confirmed
applied version. A stale revision or mismatched digest is rejected.

The server owns source identity, URL and destination policy. The only
editable source field is the bounded inert freshness interval. Registration
uses the pinned Source, WatchReview and WatchStore.register semantics at
`704865142b07ef357fe462a6f9f33e9f5b67ef5a`. Source and review record schemas
and the existing registration method match that pin. No watcher job is
enqueued by registration. The independent reviewer has an explicit grant,
distinct identity, current epoch and a time-bounded durable decision for
the exact version and its digest. The apply endpoint has its own grant and
checks both principals' current authority before dispatch.

The application reservation contains the original server operation ID,
owner, canonical scope, version, payload digest and exact WatchReview.
It is committed before dispatch. RulesWatcher commits the reviewed source
and original decision together. Lookup validates that retained decision,
the reviewed source artifact and the expected current revision. Completion
commits both the receipt evidence and applied pointer in DM-2. If the
original effect is unknown, its hold fences the scope. Repeated
application requests return the original receipt status. Recovery only
looks up the original effect. Missing, conflicting or unavailable evidence
keeps the scope held. The approved offline scope has no terminal negative
evidence or operator hold-clearing command.

## Offline HTTPS surface

The source resource is `/workspace/modules/ruleswatcher/system/source`.
All commands require recent authentication and pass existing Origin and
CSRF checks. The source roles additionally require registry read access.

| Method and suffix | Required permission | Result |
|---|---|---|
| GET resource or `/versions/{version}` | `source:read` | Scoped desired/applied pointers, redacted reviewer status and observed source registration evidence. Original receipt visible only to its applicant. |
| POST `/proposals` | `source:propose` | Append snapshot on exact expected desired version. Returns version and digest. |
| POST `/reviews` | `source:review` | Independent approval or rejection for the exact version and digest. |
| POST `/applications` | `source:apply` | Execute the original approved request once. Return confirmed evidence or a held original receipt. |
| POST `/recovery` | `source:apply` and `source:recover` | Reconcile the exact applicant's operation, version and digest, with lookup-only behavior. |

The module screen shows the source-backed offline projection. The existing
RulesWatcher budget form stays a pure preview. The source proposal and
review commands are available through the scoped HTTPS API. There is no
new browser mutation form.

The [qualification report](DM6_QUALIFICATION_REPORT.md) records the actual
evidence. The [remaining delegate matrix](DM6_REMAINING_DELEGATE_MATRIX.md)
keeps budget persistence, additional modules, production credential
association, and runtime lifecycle outside this approval. The disposition
is independent offline implementation review.
