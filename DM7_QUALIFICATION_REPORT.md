# DM-7 offline qualification report

Qualified source checkpoint `409f184c9d429e14e5b1bfb2030298017d0a4ce0`.
Reference freeze `6b43077`. Evidence targets Windows on CPython 3.14.11,
disposable process and storage fixtures, and a locked noneditable wheel
environment.

## Source qualification

All 716 source cases passed, including all 700 frozen DM-6 case IDs,
nine existing offline Launcher review cases and seven new DM-7 cases.
Strict mypy passed across 161 source files. Ruff lint passed on the
qualified source and test paths and all 14 changed Python files met
Ruff formatting.

All 718 installed-wheel cases passed, including all 702 frozen wheel case
IDs and the two installed-only import probes. The installed Chromium
scenarios ran through the HTTPS listener with disposable fixtures.

Two wheel builds matched SHA-256
`a8a26f364780d3329439221684eda3acc225a817d42b7103486dfe890f3af832`.
The dependency export matched the preserved hashed requirements. The
offline bundle's 25 wheels and license declarations verified and the
installed environment passed its package compatibility check. The
isolated interpreter resolved the audited imports inside its
site-packages and matched their bytes to the wheel.

## Failure and correction

On the pinned Launcher `07c330d`, the stable-identity behavioral case
failed at the assertion that the shared lock file remains after release.
The file was absent. With the corrected StartupLock, the same case
passes and the successor owns the same file identity. A separate live
subprocess holds the lock and refuses a concurrent acquisition until it
exits. On Windows the test allows a bounded interval for OS handle
cleanup after abrupt process exit.

An early HTTPS test sent a body with the foreign Origin. The bounded
admission rejected its headers while the client was still sending the
body, and Windows surfaced a TCP reset. The final test verifies the
foreign Origin with a bodyless diagnostic/status request and tests CSRF
separately on a POST. The existing parser policy remains intact.

## Observed scope

| Evidence | Verified behavior |
|---|---|
| Lock before/after and subprocess contention | Persistent file and stable identity across release, exclusive ownership while held, and reacquisition after process exit. CLI and control fixture share the approved root lock filename. |
| HTTPS and authorization | Exact hosting through DM-3, unauthenticated viewer denied, account-scoped snapshot, read-only mutation rejection, denied foreign Origin and invalid CSRF, separate viewer/start permissions, and blocked stale generations. |
| Inert owner and original recovery | CLI lock excludes the fixture, repeated original start returns one receipt, generation binds stop, and crash before or after spawn preserves the hold. Lost acknowledgement after an original stop completes from owner evidence after restart. Other principals cannot recover it. |
| Installed-browser coverage | Unified monitoring, management and Launcher tabs, diagnostic read, synthetic start and stop, logout, and inherited DM-5 and DM-6 scenarios. |

Linux and production storage/ACL semantics remain unqualified. The first
profile has no authority over trading, protecting processes or account
lifecycle. Phase 7.7, Guardian, SHIVA, operational hosting and the pending
DM-6 delegates remain gated. See the [implementation report](DM7_IMPLEMENTATION_REPORT.md).
Stop at independent DM-7 offline implementation review.
