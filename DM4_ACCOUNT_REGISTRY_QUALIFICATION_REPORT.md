# DM-4 registry qualification record

Incremental verification ran the complete management UI integration
selection under CPython 3.14.11. The cases cover exact owner and
account scope, registration replay and request conflicts, alias and
identity concurrency, normalized alias retention, leading zeroes, bounded
directory pagination, transactional migration rollback, registration
before-commit and after-commit process exits, workspace reopen, stale
configuration ETags, and separate credential/configuration holds.

The real HTTPS registered browser flow completed all nine steps, stored
and verified a synthetic credential, associated its exact version,
applied the initial disabled configuration, then created a new desired
revision and verified that the applied version stayed at the previous
version through page reload. Six browser PNGs include the registration,
directory, account detail and desired revision. The test-only browser host
used a scoped exception for its disposable key; real HTTPS tests verify
local TLS trust independently.

No production authority, broker connection, native provider, live account,
operational browser serving or physical storage fault tolerance is
qualified. A post-effect interruption of a separate DM-3 command can
leave a conservative hold. Registration itself has atomic receipt
recovery because it makes no provider or cross-store effect.

## Final source and build evidence

Candidate `aa25643` passed all 633 source tests on CPython 3.14.11, including
all 623 previously qualified source cases. Two locked builds matched
SHA-256 `1be955ed9a36d4e3d0be691c45e2b06ff752469113d453f77e54522a049c8568`.
The noneditable installed wheel passed all 635 tests, including both
unchanged wheel probes. Strict mypy, Ruff, formatting, dependency checks
and isolated wheel provenance passed.
The browser automation and screenshot completion checks evolved separately
after the wheel candidate. Runtime source and collected tests match the
qualified source. An initial browser run passed its screen assertions but
observed Windows profile cleanup contention. The harness now requests
graceful closure before attempting to clean the temporary profile.
