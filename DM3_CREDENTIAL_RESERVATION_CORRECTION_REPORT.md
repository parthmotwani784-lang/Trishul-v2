# DM-3 credential reservation correction

## DM3-R06 before-fix evidence

The independent review reported the overwrite at implementation checkpoint
`e6748cf`, review checkpoint `eb4e66d`. Source inspection confirmed that
the reviewed synthetic service checked the complete replacement reference
and its version. The destination used at the provider was keyed by account
and credential UUID, independent of version. The shared synthetic provider
permitted overwriting an existing destination. This report records the
independent reproduction and source confirmation. It includes fresh
post-fix behavioral evidence. No executable overwrite reproduction was run
as part of this correction.

## Effect paths

| Path | Corrected reservation and provider behavior |
|---|---|
| Write | The shared authority allocates a destination before effects. The credential service obtains the destination and operation ID by claiming the exact pending reservation. Provider creation is atomic and refuses an occupied destination. |
| Replace and rotate | Both paths use the same guarded staging method. It checks the next version, a UUID distinct from the original, and existing durable metadata by UUID. Reservation admission also checks destination UUID reuse across writes and stages. |
| Revoke | Dispatch claims the original reference and native operation ID from the reservation. The independent protection verifier still checks the exact reference, account, purpose and protection evidence before deletion. |
| Confirm | Confirmation checks the original staged operation, replacement destination and protection proof identity. Correlated staging requires a reservation for confirmation. Distinct UUIDs are required before retirement, and the existing durable terminal correlation remains in use. |

Dispatch uses a one-time SQLite claim against the original durable binding
and exact verified authorization context. Pending records from the previous
schema may still be inspected for evidence. The dispatch path requires a
context binding, so older records cannot authorize another execution. Recovery
remains lookup-only. An ambiguous effect or ambiguous legacy operation
continues to hold its account lane.

The new tests verify that normal replacement and rotation leave the
original provider entry intact, that an unissued or consumed operation ID
cannot dispatch, that another valid context cannot claim an existing
reservation, and that concurrent provider creation preserves the first
entry. Existing crash, reservation conflict, handover and protection tests
remain part of qualification.

An initial source run passed all 613 tests, then strict mypy identified
the moved action type's import path. The type import was corrected in
`82f87ac`. The initial source and tooling logs are preserved under
`review/initial-qualification/` in the review ZIP.

## Final qualification

The source qualification at `82f87ac19a4630b6e86a01dff34c5dc8284519de`
passed 613 tests on CPython 3.14.11, including all 608 prior cases. The
noneditable installed wheel passed 615 tests, including both unchanged
installed-wheel probes.
Strict mypy passed for 17 source files, and Ruff lint, formatting and
locked dependency checks passed. Two locked wheel builds matched SHA-256
`041a25b2bb3ea53d8f30c3db0974907e1d469363528bfb984ce92b291e712654`.
The installed provenance check resolved `trishul` inside the dedicated
environment's `site-packages` and verified the bytes against the wheel.
The 409 historic tests remain unchanged. Raw final logs are under
`review/qualification/` in the ZIP.
