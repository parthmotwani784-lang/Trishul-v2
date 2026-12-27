# DM-7 security, ownership and shutdown design

## HTTPS and authority

Use DM-3's loopback TLS, exact Host and Origin validation, bounded parser,
same-origin admission, Secure HttpOnly session cookies, CSRF and recent
authentication. Use explicit profile-scoped grants for status,
diagnostics, start, stop and recovery. Mutation never derives from
monitoring access, ownership display or registry-read grants. Validate
the selected immutable profile, expected generation, request identity and
current grant at dispatch. Reads filter authorization before enumerating
profiles, modules, receipts and histories. A withdrawn grant denies future
actions and access even when the browser retains a previously loaded view.

Propose a local same-origin shell serving a fixed set of package assets
with known hashes and media types after the existing request admission
checks. Use a restrictive CSP with pinned asset policy, no inline
unapproved script, frame denial, no CORS or service worker, and no
filesystem path translation or directory listing. Retain current
read-only monitoring routes and reject unsupported verbs. Stage an
explicit in-process projection adapter, avoiding token forwarding or
proxying arbitrary destinations. Scope and scrub status, logs, errors and
receipts. Keep credentials in DM-1 and authorized consumers. Operational
certificate provisioning, trust, rotation, bind policy and packaging
need approval. The test fixture host is qualification evidence.

## Exclusive process ownership

- Reuse Launcher StartupLock and require a single OS lock object on a
  persistent file in the approved canonical local root. Pin the root and
  lock file identity while owned. Reject aliases that cannot be proven
  equivalent, reparse/symlink redirection, unsupported storage, unsafe ACLs
  and root replacement. Use the same lock namespace for CLI and Dashboard.
- The current `StartupLock.release` unlocks and closes before unlinking.
  A successor may acquire the same file between those steps. On a
  filesystem that permits removal of the open file, unlink then permits
  another pathname acquisition on a different file. This is a source
  finding. Require a persistent file and a deterministic release/acquire
  race test before browser starts. Restrict stable file provisioning and
  removal to the reviewed owner path. PID metadata remains diagnostic.
- Bind each generation to the profile, root identity, owner identity and
  verified child process handles with creation identity. Only an owning
  signal or platform handle may act. Bare PIDs, executable names, old
  parent IDs, lock file contents or reused endpoint addresses provide
  insufficient evidence. A dedicated bounded worker group may contain
  approved cold workers. Protective runtime stays out of any group subject
  to automatic termination.
- Loss of a parent can release its OS lock while descendants remain.
  A replacement owner must verify the prior generation's exit or
  continuity, discover outstanding effects through trusted original
  evidence and refuse any workload start while an orphan, scope conflict
  or uncertain prior instance persists. No adoption, broad process-table
  kill, clearing lock files or automatic restart on timeout. A cold
  optional child may use an approved bounded retry policy only with a new
  observed generation and verified prior exit. The first profile has
  no automatic process restart.

## Durable intent and recovery

Reuse the DM-3 journal and current request-admission semantics where
compatible. Require the owner-side durable operations and evidence
extension before publishing mutations. Bind each original command to
issuer, actor and scope, profile/config digest, canonical root, expected
generation, action and original operation ID. A transaction records intent
before dispatch and serializes conflicting lane operations. Repeat
requests resolve their exact receipt. A different request cannot displace
an unresolved original.

The Launcher owner records ownership acquired, process creation/readiness,
fence and reconciliation milestones, and verified exit/completion. The
management receipt captures exact, durable positive evidence or a
terminal denial with proof that a delayed effect cannot occur. Lock
absence, stale metadata, timeouts and process discovery alone establish no
terminal outcome. Recovery after a crash reads original owner evidence and
updates the same receipt. It never respawns children, repeats shutdown,
replays broker-related effects or advances configuration. Holds release
only for verified matching original outcomes. The heartbeat and
diagnostics never issue or clear a receipt.

## Protection-preserving shutdown

1. **Fence before teardown.** Record the stop intent and obtain the
   owning runtime's current-generation acknowledgement that new admissions
   and final dispatch are closed. The initial approved fixture can use
   its scoped `OfflineRuntime.stop_intake()` path where verified.
   Operational use requires the independently qualified Phase 7.7 fence,
   including prepared and already admitted new-risk operations.
2. **Preserve and reconcile.** Retain Guardian and SHIVA, valid protective
   leases, credentials, reservations, exits/cancels, independent holds and
   reconciliation. Preserve the original identity of ambiguous or
   in-flight work. Verify obligations are resolved before stopping any
   required protecting process. An unknown fence or unresolved obligation
   keeps shutdown held and leaves the required protective path running
   where available. If a required process fails, report recovery required
   and keep new risk closed. A separate authorized handover or emergency
   policy would be needed for any protective takeover or liquidation.
3. **Stop only verified owned auxiliaries.** After the fence, stop bounded
   cold work, drain permitted notifications and capture a final redacted
   observation. Keep the control/receipt surface available while the
   request resolves. Shutdown failures remain explicit. No notification
   timeout can justify removing a protective process.
4. **Close and verify.** Close runtime resources and verify exact worker
   handles, threads and authority writers are quiescent. Record the
   owner-side terminal outcome, then release the runtime lock. Allow the
   management layer to finish its original receipt after owner completion.
   Preserve existing CLI outcome bits (1 execution, 2 auxiliary, 4
   monitor) and interrupt behavior where applicable. Keep detailed
   structured states beside the scalar result.

## Health, resource and storage bounds

Use operating monotonic time for deadlines and freshness aging and
redacted UTC observations for audit. Never derive a deadline from fixture
market time. Report readiness stale or unavailable on heartbeat loss,
regression, future observations, wrong generation or unavailable dependency.
Keep untrusted monitor/dashboard failure from stopping independent
protection. Mandatory uncertain evidence fails closed for admission.

Use bounded background snapshot refresh, one in-flight refresh per
source, last-known observation marked stale, bounded pagination and queue
backpressure. Reuse DM-3 connection, handshake, dispatch, response and
deadline budgets. Qualify actual platform caps and use separate cold
worker storage and quotas. Monitor CPU, memory, disk/free space, open
handles, queue depth, refresh age and drain progress. Limits must be sealed
in the reviewed profile and assigned per service class. A cold worker may
be throttled or refused admission on overload. A resource ceiling or bad
dashboard health must not kill the independent protection path. No new
latency or capacity claim is derived from the design.
