# ND-ADR-001 v1: Blocking provider lifecycle and deadline decision

Status: **PROPOSED; NOT APPROVED; NOT IMPLEMENTED**. Date: 2026-12-26.
Scope: existing Notification Delivery only. This does not authorize another
dispatcher, scheduler, database, dependency, live delivery or development phase.

## Decision needed

Select and approve the mechanism that makes an external provider worker unable
to submit before its durable ownership may end, with an enforceable total
operation budget including DNS, credential resolution, TLS, transmission,
acknowledgement and cleanup. Select the shutdown and restart contract when
termination or acceptance cannot be proved. Preserve unknown external effects
without automatic resubmission.

## Evidence requiring the decision

The existing async provider port exposes a receipt or exception but no worker
quiescence/termination evidence. All three external providers use blocking
stdlib clients through `asyncio.to_thread`. Cancelling the await does not stop
the running thread. SQLite dispatch wraps that await in `asyncio.timeout`.
Finalizing a timed-out claim deletes its lease. A five-minute lease also expires
independently of whether the worker can still send. Local database fencing cannot
revoke an already running socket operation.

The native Telegram connection counterexample holds its first `sendall` at a
barrier. A 0.1-second dispatcher timeout produces a dead letter while that worker
is still blocked and can send. After explicit cancellation, a second manager
recovers the expired claim as unknown without resubmitting; releasing the old
worker then submits the original HTTP request. No external network is used.

`timeout_seconds` does not establish a total deadline. Webhook delivery ignores
that argument and uses independent socket timeouts. `http.client`/`smtplib`
perform blocking work; repeated reads can consume successive socket timeouts.
DNS resolution and the injected synchronous credential resolver have no total
deadline/termination contract. Webhook health performs blocking connect directly
on the event loop. These latter statements are source evidence, not elapsed-time
measurements or exhaustive runtime qualification.

## Alternatives for owner review

1. Keep threads and wait for completion while retaining the existing durable
   claim. This can improve cancellation safety, with explicit bounded admission,
   but cannot guarantee a hard total deadline for arbitrary blocking DNS,
   resolver or socket work. It therefore does not meet the current full ND-V09
   criterion on its own. Accepting that limitation requires an explicit scope
   decision; it must not be called deadline qualification.
2. Approve a cancellable I/O and resolution lifecycle behind the existing port,
   including worker quiescence acknowledgement, finite admission and owned
   shutdown. Demonstrate every blocking boundary and cleanup is within the total
   budget. Any dependency or contract changes need separate explicit approval.
3. Approve a terminable isolation boundary for the blocking provider operation,
   still controlled by the existing dispatcher/outbox. A hard stop requires
   confirmed worker termination before releasing local ownership; a possibly
   transmitted effect remains unknown after termination. Resource and credential
   lifetime implications require review. No such boundary is introduced here.

No alternative is selected by this proposal. A shield alone, lease renewal
alone, or a shorter outer timeout cannot establish all current requirements.

## Required acceptance evidence after a decision

Use the existing NotificationManager, routing, dispatch and SQLite persistence.
Retain pending intent before transmission; fence every durable update. Bound
workers, queued admission, resolver/DNS work and the total operation lifecycle.
Demonstrate cancellation before/during transmission, lost acknowledgement,
late completion, lease expiry, competing managers, restart and shutdown. Prove
the original worker cannot transmit once ownership ends. Preserve confirmed
acceptance across cleanup/persistence failure when authoritative evidence exists;
otherwise preserve uncertainty and never automatically retry it. Do not claim
exactly-once external delivery or physical power-loss durability.

Owner approval of this versioned proposal (or an amended decision) is the next
gate. No master blueprint, risk semantics or other worktree is changed.
