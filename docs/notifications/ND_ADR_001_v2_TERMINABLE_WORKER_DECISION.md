# ND-ADR-001 v2 — Terminable provider operations

Status: **Alternative 3 selected and authorized by owner; implemented candidate
awaiting independent offline acceptance**. Qualification scope and open gates are
recorded in `NOTIFICATION_FINAL_QUALIFICATION_MATRIX.md`.
Supersedes v1's unselected-alternative status, preserving
that proposal and the original audit. Scope: Notification Delivery offline only.
Starting review HEAD: `f25c96bc51dfd5355e70066eb1434b7989715e73`.

## Retained authority

NotificationManager, its existing dispatcher, routing, SQLite outbox, pending
attempt, retry policy and fenced claim remain authoritative. No second manager,
dispatcher, scheduler, database, credential store or risk authority. Guardian,
Risk Authority, SHIVA and independent workstreams are unchanged. Native provider
operations become private worker operations; public delivery cannot submit
without the dispatcher's persisted exact operation binding. In-memory persistence
cannot authorize an external effect. Immediate, batch and retry paths reuse the
same durable claim path. Health is nonmutating and independently bounded.

## New lifecycle boundary

A binding identifies notification, recipient, provider, attempt number, attempt
ID, outbox ID, exact claim token, random operation nonce and OS guard scope.
The dispatcher acquires a preparation guard, then persists this binding with the
pending attempt and bounded admission reservation before starting a worker.
The spawned worker establishes containment and acquires its worker guard before
reporting READY. Only after current fenced ownership is revalidated may the
parent send PERMIT. There is no credential resolution, DNS or delivery before
PERMIT. All replies carry the exact operation identity. Unknown identities and
oversized/malformed IPC fail closed. Untrusted provider data is never unpickled.

The process boundary is an execution adapter controlled by the existing
dispatcher, not an additional queue or delivery scheduler. No delivery operation
may escape that boundary. Existing provider unit harnesses may test private raw
operations with synthetic transports; production entry points remain fenced.
Historical counterexamples remain unchanged, with documented process equivalents
where monkeypatches/thread barriers cannot cross spawn.

## Process ownership

Windows uses an owned Job Object with kill-on-last-handle-close, no inherited job
handle and no breakaway permission. The parent assigns the spawned process to
the job before PERMIT. Failure to establish containment prevents transmission.
Normal termination uses the owned process handle/job and waits for process exit;
PID existence is not termination proof. A named kernel mutex held by the worker
for its entire ability to send provides recovery exclusion. A separate mutex
held by the parent covers startup. The parent releases its preparation guard
only after the worker guard is held. Both guards must be exclusively obtainable
before stale recovery may conclude the original local operation is quiescent.
Windows session scope is bound; incompatible session recovery is quarantined.

Linux uses PR_SET_PDEATHSIG(SIGKILL), with the parent identity checked after
arming it, before READY/PERMIT. The worker has an owned process group for explicit
termination. Abstract UNIX socket bindings are lifetime guards for preparation
and worker phases, in the same kernel namespace. Bind contention prevents
recovery; boot/scope mismatch requires fail-closed handling. Guard lifetime
extends through worker cleanup and process exit. No arbitrary subprocess-spawning
resolver or provider extension is qualified by this decision. Windows and Linux
support must be reported separately from locally executed tests.

Parent failure before containment/PERMIT cannot authorize delivery: the child
awaits permission on an inherited private pipe, and EOF exits. Failure after
PERMIT invokes OS containment. Even if OS termination is delayed, an occupied
worker guard prevents recovery from releasing the operation for resubmission.
Recovery never relies solely on a PID, future cancellation or expired lease.

## Deadlines, cancellation and quarantine

One monotonic budget starts before startup and covers startup, credential
resolution, DNS, connect, TLS, send, acknowledgement and cleanup. Breach or caller
cancellation initiates termination. The parent waits for quiescence using the
owned process handle; it never claims a physically guaranteed OS termination
deadline. A bounded termination-confirmation wait can expire, but the operation
then remains quarantined, consumes admission capacity and degrades/blocks the
service. No lease expiry releases a live operation. Late results cannot change
durable state or metrics without exact current fencing.

Confirmed acceptance is emitted before optional body/connection cleanup and is
retained independently. A worker with a valid acceptance reply is still stopped
and confirmed quiescent before ownership ends. Missing acknowledgement or any
possibly transmitted effect is unknown and is never automatically retried.
Even termination does not prove an external server did not accept a request.

## Credentials and IPC

Credential references remain configuration. The existing resolver interface is
retained; no native store is modified. A process-safe resolver/factory must be
supplied through a trusted internal interface. Unsupported resolver transfer or
construction fails before PERMIT; no plaintext fallback or extra credential
store. Synthetic offline resolvers are permitted. DM-1's worktree is neither
merged nor changed; its operational integration requires compatible process-safe
construction and separate evidence.

Secrets may exist only in process memory and private anonymous/inherited IPC
needed for authorized resolver use, never argv, environment, lock metadata,
databases or persistent IPC artifacts. IPC diagnostics and results contain only
allowlisted status/evidence fields, fixed error codes and the operation binding.
Raw exceptions, traceback chains, SMTP/HTTP bodies and arbitrary retry metadata
are excluded. Parent metrics are updated once from fenced terminal results,
never directly by stale workers. Child logging/stdout/stderr are suppressed.

## Bounds and acceptance

Finite concurrent operations and admission capacity are enforced in the existing
durable store and supervisor. Input, response and IPC sizes are bounded. Worker
memory/CPU containment and startup failures must fail closed where supported;
OS/platform limits and any unqualified boundary must be explicit. Shutdown
revokes admission, terminates active workers, confirms exit or retains quarantine
before closing persistence. Nonmutating health uses the same bounded process
mechanism and cannot POST a notification or block the event loop indefinitely.

Required evidence includes all owner-requested cancellation, blocked resolver,
DNS/TLS/send/ACK deadlines, cleanup-after-acceptance, lost ACK, competing manager,
lease expiry, stale token/identity, actual worker and parent termination,
startup/IPC/termination failure, quarantine, shutdown, admission saturation,
multi-recipient/filter and confidentiality matrices. Use synthetic transports
and disposable SQLite only. Preserve historical failing evidence and all
legitimate regression assertions. Exact locked CPython 3.14.11 environment,
installed-wheel provenance where applicable, full notification/application
regressions, strict mypy and Ruff remain acceptance requirements.

This decision authorizes implementation, not a passed lifecycle, termination,
durability, dependency, provider or production gate. No push, merge, real delivery,
new dependency, trading, native-store mutation or automatic phase promotion.
