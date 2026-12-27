# DM-3 offline freeze

Review checkpoint `29f7523` and previously qualified implementation
`82f87ac` remain in history. The independent review confirmed the DM3-R06
overwrite correction and found a separate destination reservation defect.
The old lookup compared a 32-character prefix with the canonical UUID,
which has 36 characters including hyphens.

Four ledger-only regressions failed before the correction on CPython
3.14.11. They cover independent reservation identities, the same UUID at
different credential versions, and two distinct concurrent claims. The
same cases passed after the fix. They also verify that UUIDs differing
in their final character can both be reserved. No provider is invoked
in these regression cases.

Reservation admission validates the canonical credential reference and
compares the complete destination namespace before its version suffix.
The existing immediate SQLite transaction serializes the lookup and insert.
Write, replace and rotate share the uniqueness check. Confirmation binds
the destination already reserved by the original operation. Dispatch,
protection verification, lookup-only recovery and unresolved holds retain
their previously qualified behavior.

The freeze applies to the synthetic, offline DM-3 implementation. Native
provider qualification, production authorities, unresolved legacy holds,
production access and historical or rollback interfaces remain separate
gates. DM-4 design may use the frozen API as an input to its owner review.

Candidate `28a9ea133afb76883372ab34eb7425b5a51289bf` passed 617 source
tests, including the 409 unchanged DM-1/DM-2 regressions.
The actual installed wheel passed 619 cases, including both unchanged
installed-wheel probes.
Strict mypy, Ruff lint and formatting, locked dependency verification and installed
dependency checks passed. Two offline builds produced identical wheels
with SHA-256 `ac5543e5c53723eaa9f69d400fa970c216a47a14da123364b2e61a74f9ea89ea`.
Isolated imports resolved to the disposable environment and matched the
wheel bytes. The review ZIP contains the failing-before and final logs.

A preliminary wheel run of `702c890` recorded two subprocess timeouts in
unchanged recovery cases while the final source run was also active.
Both passed on the final wheel. The preliminary source and wheel logs are
preserved separately under `review/preliminary-qualification/`.
