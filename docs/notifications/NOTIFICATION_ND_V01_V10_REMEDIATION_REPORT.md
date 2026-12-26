# ND-V01–V10 remediation report

Date: 2026-12-26. Status: **BLOCKED BEFORE IMPLEMENTATION**.

Source checkpoint: `5e7c7171a689935d86a39d0c5cadc85cee8892bb`.
Local evidence commit: `e9c854b88b6506981f1b082ee4f5249b9561b7cb`.
No provider, manager, routing, dispatch, persistence, contract, dependency or
existing test assertion was modified. The new qualification tests reproduce
17 unsafe outcomes across ND-V01–V09; two native transport controls pass.
The full defect-by-defect source/test acceptance matrix and raw results are in
[the independent audit](NOTIFICATION_FINAL_INDEPENDENT_AUDIT.md).

## Stop decision

The requested ND-V09 hard total deadline and ownership criterion cannot be
claimed by keeping the current uninterruptible thread lifecycle. Cancelling
the coroutine is not cancellation of the thread. Retaining the thread until it
finishes is insufficient to guarantee a hard bound on unbounded DNS/resolver
work. Database fencing is insufficient to stop the original network operation.

The task explicitly requires documenting this kind of blocker and stopping.
[ND-ADR-001 v1](ND_ADR_001_BLOCKING_WORKER_LIFECYCLE_PROPOSAL.md) presents the
concrete lifecycle/termination decision and required evidence. It is proposed,
not approved. No alternate dispatcher, database, scheduler, credential store or
architecture workaround was implemented. No deadline criterion was weakened.

## Remediation still required after the decision

| ID | Required correction; not yet implemented |
|---|---|
| ND-V01 | Separate hostname syntax, literal-IP validation and all-DNS-answer validation; reject mixed unsafe answers; preserve native validated-IP pinning and verified hostname/SNI behavior |
| ND-V02 | Use existing P0-most-urgent ordering; enforce provider/recipient category and priority filters consistently through trusted manager routes; preserve emergency contracts |
| ND-V03 | Make observed authoritative HTTP acceptance terminal before body read/close; preserve it through timeout, oversized/malformed body, disconnect and cleanup failure |
| ND-V04 | Compare full canonical HTTPS destination identity before resolving delivery credentials; define host/default-port normalization and exact path/query semantics; reject userinfo/fragments/ambiguous URLs without echoing secrets; retain legitimate trusted SMTP/Telegram recipients |
| ND-V05 | Use fail-closed globally routable unicast policy for literals and every DNS answer, including mapped/special-use ranges; close raw sockets on TLS construction failure; retain verified TLS/SNI and no redirects |
| ND-V06 | Emit fixed safe diagnostics; remove unsafe causes/original-error fields; sanitize constructors, credential/connect/SMTP/HTTP/health/retry metadata and serialization; verify short/encoded/URL canaries and formatted tracebacks |
| ND-V07 | Require well-typed Telegram message evidence and intended-chat correlation; incomplete success is unknown, not confirmed acceptance or proven rejection |
| ND-V08 | Select one authoritative attempt-accounting boundary compatible with worker lifecycle; exactly one terminal classification; publish unknowns separately; test concurrency/cancellation/late completion |
| ND-V09 | Resolve the proposed lifecycle/deadline decision; prove resource bounds, quiescence before ownership release, no overlapping retry, recovery and uncertainty retention using existing durable infrastructure |
| ND-V10 | Add full matrix, complete provider/manager end-to-end coverage and genuine passing-after evidence on corrected code; repeat required qualification in a reconciled locked environment |

Full hostname/query canonicalization, Telegram alias correlation, secret surface
coverage and provider filter matrices have not been implemented or qualified by
this audit. Only the explicit counterexamples and controls listed in the audit
were run. The existing 232 notification tests passing does not close any failed
safety gate.

## Review deliverables supplied

The independent audit, this report, a prominently superseding qualification
entry, preserved historical HANDOFF/status with appended blocked entries,
versioned decision proposal, new offline tests, reproducible runner and raw
evidence are supplied. The regenerated review archive contains the full
notification source tree (contracts, ports, providers, routing, dispatch,
persistence), tests, relevant shared contracts/ports, governing/design/review
documents, source ancestry/inventory/diffs, exact interpreter/import/dependency
provenance and a SHA-256 member manifest.

The original review ZIP is preserved under its checkpoint-specific name.
The new archive and its external SHA-256 identify a **blocked review**. No
passing-after file is fabricated. Final exact commit and archive digest are
reported in the delivery reply and archive provenance; git artifacts are
generated after the final local report commit so that HEAD is exact.

## Verification summary

CPython 3.14.11; worktree imports verified. Existing notification unit: 216
passed; integration: 16 passed; offline launcher regression: 9 passed. New
qualification: 17 failed, 2 passed. Strict mypy (33 source files), Ruff and
formatting passed; pip check passed. Exact lock check failed (19/24 matches).
No skips or xfails in these completed test runs. Failed harness setup/import
attempts are retained separately; all unexecuted full acceptance requirements
are deferred. No package install, network delivery, trading, push, merge or
other worktree modification occurred.
