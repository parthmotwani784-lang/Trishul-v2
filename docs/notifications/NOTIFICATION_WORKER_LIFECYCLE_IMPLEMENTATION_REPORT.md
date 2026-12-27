# Notification worker lifecycle implementation report

Date: 2026-12-26. Scope: owner-selected ND-ADR-001 v2, corrected independent
**offline implementation review**. No deployment, phase promotion or real
provider qualification. Starting checkpoint `f25c96bc51dfd5355e70066eb1434b7989715e73`;
original audited provider source `5e7c7171a689935d86a39d0c5cadc85cee8892bb`.
Decision commit: `edc338f883333ae980295b742d34debb6efd2240`.
Implementation/evidence commit: `6942c5ccb0701d593c0757fb793385c2dfd4dc33`.

## Implemented boundary and retained components

The existing manager, dispatcher, routing, persistence, retry rules, provider
port and credential resolver remain authoritative. No second queue, scheduler,
manager, database, credential store or risk authority was introduced. New code:

- `contracts/worker.py`: frozen exact binding and bounded outcome taxonomy.
- `services/process_ownership.py`: preparation/worker lifetime guards and owned
  OS containment. Scope mismatch and API failure deny recovery.
- `services/provider_worker.py`: finite process execution adapter, private IPC,
  total monotonic budget, independent deadline watchdog and termination checks.
- `services/worker_child.py`: containment/READY/PERMIT bootstrap, bounded trusted
  input, input-to-binding checks, fixed JSON evidence and process exit.
- `providers/external.py`: public submission denial outside durable dispatch,
  shared route filters, safe diagnostic boundaries, terminal accounting and
  bounded nonmutating health execution.

The existing SQLite file gains an additive `notification_workers` table. Each
row binds operation nonce, outbox, claim token and full binding, with state and
optional allowlisted acceptance evidence. No credentials are stored there.
Tests use disposable files only; no active database was opened or migrated.
Concurrent old/new writers and existing legacy active external attempts are
**not qualified** by this additive schema. Operational migration needs review.

## Permission and recovery sequence

1. Existing intake commits the envelope/outbox. Existing dispatch commits the
   stable recipient pending attempt before any child permission can exist.
2. The parent obtains a preparation guard and atomically reserves finite capacity
   in the existing store against that exact pending attempt and unexpired token.
3. A child starts without provider/credential deserialization. Windows containment
   is assigned before its initial control input; Linux arms parent-death behavior
   and checks parent/scope. It acquires the worker guard and sends READY.
4. The parent revalidates the exact binding and current unexpired claim. Only then
   may the private input packet authorize credential resolution, DNS or delivery.
   Worker guard ownership precedes preparation-guard release.
5. The parent validates every bounded JSON frame against the complete binding.
   Provider acceptance is persisted independently before optional cleanup. It is
   monotonic: later stale local pending/unknown snapshots cannot erase a committed
   success. A lost callback acknowledgement after commit is reconciled by lookup
   of that same worker record, not another network submission.
6. Normal completion, cancellation and deadline breach all require confirmed
   local process exit before ordinary ownership completion. A late result cannot
   publish metrics or state through a changed token. Only the parent records a
   terminal metric classification, once, after fenced worker completion.
7. Expired-claim recovery checks **both OS guards in the original scope** inside
   the store's serialized recovery decision. A live preparation/worker blocks
   recovery. Once quiescent, original pending external effects recover as unknown
   without resubmission; persisted original acceptance recovers as success.

`finish_worker` is an exact-token, once-only state transition; process exit and
fencing, rather than a PID check, are the basis for accepting completion.
An unknown external effect remains nonretryable through the existing recipient
status path. No provider exposes authoritative lookup for an uncertain generic
Telegram send, SMTP DATA or webhook POST in this implementation. None is invented.

## OS ownership and deadlines

On Windows, an owned Job Object uses kill-on-close, a one-process active limit
and a 512 MiB process-memory limit. The job handle is not inherited. The actual
base CPython executable is used because the Windows venv launcher itself starts
another process; package paths still point to the dedicated environment. Local
tests verified assignment under the host's existing job, actual worker exit,
parent-process termination, guard release and restart recovery.

Windows guards are named kernel mutexes in the recorded session. The parent
holds preparation on the event-loop thread; the child holds its worker mutex
until OS teardown. The in-process guard registry also prevents mutex reentrancy
from masquerading as quiescence. Names contain a random operation nonce only.

Linux implementation uses PR_SET_PDEATHSIG(SIGKILL), a post-arm parent check,
an owned process group, abstract UNIX lifetime guards scoped to boot/net namespace
and UID, and CPU/address-space/core-dump limits. **Linux was not executed locally**;
Linux lifecycle, termination, parent-death and installed-wheel runtime gates remain
open. Parent-death behavior can also terminate a child when its creating parent
thread exits; that is conservative failure, not an exactly-once claim.

The independent monotonic watchdog requests termination even while the main
execution coroutine is waiting for SQLite permission/acceptance callbacks.
Startup, serialization, credential resolution, DNS, TLS, transmission, ACK and
cleanup are inside the operation budget. Default delivery budget is 30 seconds;
the adapter accepts positive budgets through 120 seconds. The nominal confirmation
wait is two seconds. These are service policies, **not physical OS guarantees**.

If startup cannot be observed complete, or termination cannot be confirmed,
the slot and guard remain quarantined, admission is blocked/degraded and the
durable operation remains protected. There is no automatic repair, PID-based
release, or blind replay. A quarantined operation may need service restart and
authoritative review after OS quiescence; automatic quarantine reaping is not
qualified. A blocking startup helper can finish late, but cannot receive PERMIT.

OS references: [Windows Job Objects](https://learn.microsoft.com/windows/win32/procthread/job-objects),
[job assignment](https://learn.microsoft.com/en-us/windows/desktop/api/jobapi2/nf-jobapi2-assignprocesstojobobject),
[mutex wait/abandonment](https://learn.microsoft.com/en-us/windows/win32/api/synchapi/nf-synchapi-waitforsingleobject),
[Linux parent-death semantics](https://www.man7.org/linux/man-pages/man2/PR_SET_PDEATHSIG.2const.html).
These explain APIs; the test logs establish the reported Windows runtime evidence.

## Credentials, IPC and resources

`CredentialResolver.resolve` is unchanged. The currently qualified transfer is a
bounded, scoped **synthetic resolver snapshot**, limited to the operation's
credential references. It is ephemeral private process input, not a second
credential store. Operational/custom resolver objects fail closed. The DM-1
worktree and native store were neither merged nor changed. An operational
process-safe DM-1 adapter remains a separate integration/qualification gate;
this report does not claim live credential compatibility was exercised.

No secret travels in argv, environment, database, guard name, output frame or
persistent IPC file. Private inherited pipes carry trusted input. Input uses
pickle only for trusted local configuration/resolver types; untrusted child
output is never unpickled. Output is bounded JSON with exact binding and only
allowlisted integer/boolean acceptance fields. Child logging and stdout/stderr
diagnostics are suppressed. Raw exceptions, HTTP/SMTP bodies, redirect locations
and arbitrary retry metadata are not returned. Safe public exceptions are raised
outside the catching handler, removing raw cause/context/original-error objects.

The standard dispatcher allows two worker operations; SQLite enforces capacity
across managers sharing that file. Supervisor admission has no unbounded work
queue. Process input is limited to 1 MiB, evidence frames to 16 KiB and the frame
queue to eight. Synthetic credential fields are bounded and scoped. Health has
one operation per provider and three shared process slots; unconfirmed health
termination retains its slot. Host-wide deployment quotas and sustained load
are not established by these synthetic checks.

## Entry-point audit

Durable drain, immediate dispatch, retry and priority batch all use the same
SQLite claim/worker path. The caller's retry number cannot create a new identity
outside durable attempt history. Unpersisted direct dispatch fails. In-memory
fallback cannot submit external provider types, including an unknown port object
presenting an external provider enum. Public external `deliver` refuses submission;
the private raw operation is invoked only inside the isolated execution adapter.

Cancellation waits for adapter termination/confirmed quiescence rather than
abandoning a thread. Manager shutdown stops admission, cancels active operations,
waits for the manual drain path, then closes persistence; quarantine stays blocked.
Health uses the same execution mechanism for nonmutating GET getMe, SMTP setup/
AUTH only, or webhook TCP/TLS only. It never sends a notification test payload.

## Actual qualification and remaining gates

The [final matrix](NOTIFICATION_FINAL_QUALIFICATION_MATRIX.md) and
`evidence/nd-v-final/` are authoritative for counts. The original assertions and
raw audit evidence are preserved; the exact original source snapshot reproduces
17 failures and 2 controls. Corrected protocol/process equivalents pass, alongside
the full existing notification suites and nine application regressions.

Windows synthetic lifecycle, actual termination, guarded durable recovery and
provider behavior pass the listed tests. Exact locked dependency inventory and
installed-wheel notification hash/process checks pass. Linux runtime, real
delivery, operational DM-1 integration, mixed-version active-store migration,
physical durability, host resource isolation/load and production remain open.
No external exactly-once delivery, physical termination deadline or production
readiness claim. No broker, protection-path, Phase 7.7 or other worktree changes.
