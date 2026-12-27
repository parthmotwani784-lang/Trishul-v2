# DM-7 offline implementation report

The implementation follows [the design](DM7_ARCHITECTURE.md) at `29c27dd`
and the [scoped decision](DM7_OFFLINE_AUTHORITY_ADR.md). DM-6 stays frozen at
`6b43077`. Prior management, configuration, credential and monitoring
authority contracts remain in effect.

## Delivered boundary

- The opt-in `management_ui.unified.unified_https` composition owns a
  disposable workspace and serves the existing renderer, management
  components and Launcher views from one loopback HTTPS origin. The
  caller supplies the excluded monitoring port, TLS assets and explicit
  synthetic login records. The optional workspace identity provides
  controlled reopen of the same disposable stores.
- Monitoring uses filtered DashboardService snapshots and the existing
  Dashboard renderer in a sandboxed frame. Monitoring routes reject
  mutation. Management retains existing onboarding, modules, credential
  protections and RulesWatcher scope. The host sends a fixed set of
  built-in assets through the existing DM-3 admission and response
  budgets. The standalone Dashboard stays unchanged.
- The Launcher view exposes current generation, scoped process status,
  bounded diagnostics and original receipt inspection. Diagnostics
  check the exact interpreter and disposable-root capacity. Imports
  and locked dependencies are verified separately during qualification.
  Observations are generated on demand. A running result acknowledges an
  owned child process, with no operational readiness or execution claim.
- Synthetic start and stop control exactly one privately spawned inert
  Python process with an allowlisted isolated command and no account,
  network, runtime-ledger or protection interfaces. The process consumes
  no workload. Stop closes its private input and verifies its zero exit
  through the original handle. There is no PID-based adoption, stop,
  force-stop action or automatic restart.

## Ownership and recovery

The offline CLI and Dashboard control use the same stable startup lock
filename and resolve the root before acquiring it. The port from Launcher
`07c330d` leaves the lock file in place on release. It rejects symlinks,
non-regular files, hardlinks and mismatched file identity at acquisition.
The behavioral test exposes file loss on the pinned version and verifies
identity through successor acquisition after the fix. Subprocess testing
exercises contention during ownership and reacquisition after process exit.

DM-3 admits recent, CSRF-protected, explicitly granted commands using the
original request key and expected generation. The owner stores its own
operation and milestone before acting. It records terminal evidence before
the management receipt. An interrupted original remains held unless
lookup confirms its exact owner evidence. Loss of a controller or owner
handle leaves uncertain generation state unavailable for new effects.
An orderly host exit closes its inert child through the owned handle.
If the original command or prior instance lacks terminal evidence, the
persisted state remains held for independent review.

## Open gates

The full Launcher preflight and runtime-readiness integration, operational
asset hosting and trust, OS-wide containment and permission controls, and
Linux qualification remain separate. The production protection-aware drain
requires qualified Phase 7.7 fencing through final dispatch, Guardian lease
and obligation preservation, and SHIVA original-effect reconciliation.
No dashboard action calls the trading fixture's intake, broker adapter,
or protected process control. The approved inert profile stays independent
of existing protective obligations.

All capabilities in the [remaining DM-6 delegate matrix](DM6_REMAINING_DELEGATE_MATRIX.md)
remain gated. Only the existing disabled synthetic RulesWatcher source
is qualified for durable module registration. See [qualification](DM7_QUALIFICATION_REPORT.md).
Stop at independent DM-7 offline implementation review.
