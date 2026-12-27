# DM-3 final qualification record

The [offline freeze report](DM3_OFFLINE_FREEZE_REPORT.md) records the
final canonical destination uniqueness correction and superseding
qualification.

## DM3-R06 final credential reservation correction

`82f87ac` passed 613 source and 615 actual installed-wheel tests on
CPython 3.14.11, including 608 prior source cases and both installed-wheel
probes. The two locked builds matched. Strict mypy, Ruff, formatting and
dependency checks passed. See the [reservation correction report](DM3_CREDENTIAL_RESERVATION_CORRECTION_REPORT.md).

## Durable credential correlation extension

Candidate `e6748cf` passed 608 source and 610 actual installed-wheel
tests under CPython 3.14.11. This covers the 24 new correlation cases,
all 55 prior DM-3 cases, all 409 unchanged DM-1/DM-2 regressions, 120
dashboard and contract cases, and both probes in the wheel run.
Ruff lint and formatting, strict mypy and locked dependency checks passed.
Two builds matched and the isolated installation was verified against the
candidate wheel. See the [durable recovery report](DM3_DURABLE_RECOVERY_QUALIFICATION_REPORT.md)
for SHA-256, recovery evidence and operational limits.

## Independent review remediation

Candidate `0554ec254eb741ea7697a96ab7cca1bab70e2186` passed **584 source tests**
and **586 tests against the actual noneditable wheel** on CPython 3.14.11.
Both runs included all 409 unchanged frozen DM-1/DM-2 regressions, 120
dashboard and contract tests, and 55 DM-3 cases. The installed run also
passed the unchanged foundation and contracts probes. The frozen source
and dependency pin comparison against `5f6f411` showed no differences in
the selected paths.

Two offline locked builds produced identical wheel bytes, SHA-256
`d66a9b3d3dbd6f5ec406eb3c5767031a34a64b8d1e2672b94a0c195cd8f2ea13`.
Hash-verified installation and isolated imports confirmed the installed
package resolves under the disposable environment and matches the wheel.
Ruff, format check, strict mypy, locked bundle verification and installed
dependency checks passed. Raw qualification logs are in the regenerated ZIP
under `review/qualification/`. The [remediation report](DM3_INDEPENDENT_REVIEW_REMEDIATION_REPORT.md)
records the before-fix evidence and [open gates](DM3_REMAINING_INTEGRATION_GATES.md).

## Original implementation qualification

The offline candidate `a967f2e96963e0fd84a2e44ab8cf9c34c294d644` passed 562 source tests and
564 installed-wheel tests under CPython 3.14.11. Both selections
include all 409 frozen DM-1/DM-2 regressions, 120 existing dashboard and contract
tests, and 33 new DM-3 tests. The wheel selection additionally passed both
unchanged installed-wheel probes. An earlier source run observed WinError 10053
in the unchanged dashboard test. Subsequent recorded qualification passed it.
Two supplemental TLS validity cases added in `d6ed39f` passed in each environment
against identical runtime source. They exercise expired and not-yet-valid leaves.

Two offline builds from committed source produced identical wheel bytes with
SHA-256 `945b4b0dbefa4326d34ac2a2b6dd46881abddea58d7808cdb74e81a83815e1c3`. The installer verified the candidate wheel hash and used
a disposable noneditable environment with dependencies from the existing
hash-verified wheel bundle. The isolated import check verified the installed
management, configuration and credential source bytes against wheel entries.
Strict mypy, Ruff lint and formatting, dependency verification, and uv pip check
passed. Source and wheel commands and raw outcomes are under
`docs/qualification/dm3-implementation/`. The frozen-source check passed
against `5f6f411`. Controlled benchmarks were outside this run.

These passing selections cover the implemented regression cases. The full
approved acceptance matrix remains open for the unexercised cases listed in
[the endpoint acceptance matrix](DM3_ENDPOINT_ACCEPTANCE_MATRIX.md) and
[remaining integration gates](DM3_REMAINING_INTEGRATION_GATES.md).
