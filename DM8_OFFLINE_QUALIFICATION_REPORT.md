# DM-8 consolidated offline qualification

The owner froze the Windows synthetic scope at `daccf94`. This
qualification exercises that product using committed test checkpoint
`859dacac01181024d45b5cd50e01e96462a2c185`. The code, schemas,
entrypoints, dependencies and locked interpreter declaration match the
freeze. [The freeze record](DM7_OFFLINE_FREEZE_RECORD.md) links the prior
archive, whose outer checksum and 72 internal manifest entries were
reverified.

## Source and build evidence

CPython 3.14.11 passed 718 source cases. The exact 716 frozen case IDs
were matched to the DM-7 run and the two unified cases passed. Strict
mypy checked 161 product modules. Ruff lint passed on the product and
qualified test paths, and Ruff verified formatting on the three changed
Python files.

Two builds reproduced the frozen DM-7 wheel SHA-256
`a8a26f364780d3329439221684eda3acc225a817d42b7103486dfe890f3af832`.
Qualification uses the locked offline wheel bundle and a disposable
noneditable installation. The import provenance checks resolve the
audited modules inside that environment and compare their bytes with
the candidate wheel.

All 720 installed-wheel cases passed, including the exact 718 frozen
wheel case IDs and both installed-only import probes. The lock export
matched the preserved hashed requirements. All 25 bundle wheel hashes
and licenses verified. The package compatibility check passed.

## Integrated evidence

The full on-host case registered a synthetic account with leading zeroes,
verified a scoped credential without exposing the fixture value,
associated it with the exact desired version, then validated, approved
and applied the configuration. The same host enforced separate
RulesWatcher review, rejected a budget write, and confirmed the disabled
source. Starting and stopping the inert Launcher left the two applied
versions and the account's disabled execution state unchanged. Grant
withdrawal blocked the old session and a fresh session with no grants.

The fault case used one disposable workspace for three missing
acknowledgements. After a closed and reopened HTTPS workspace, the
Launcher and RulesWatcher completed by original lookup. Recovering one
left the other hold in place. Missing original credential provider
evidence kept that credential receipt unknown. A competing credential
write was refused, and provider write count stayed one. Process-exit
and independently verified handover behavior are exercised in the
frozen targeted cases and rerun here.

An actual Chromium session completed the nine-step onboarding, synthetic
write-only credential entry and verification, draft, association,
approval, application and desired revision. After reload the browser
showed desired version 2 and applied version 1. The same browser verified
the module preview, read-only Monitoring separation, Launcher diagnostics,
and inert start and stop. The checks use the existing browser harness
and disposable TLS assets.

The frozen browser uses the generic “Configuration state unavailable”
label for `superseded`. The desired/applied versions remain correct.
The screenshot and existing superseded-state API assertions preserve
this presentation limitation for review.

The review ZIP at `.foundation/dm8-qualification-review/` contains
the qualification logs, DM-5 through DM-8 installed Chromium captures,
the candidate wheel and its provenance, the exact regression counts,
and the internal SHA-256 manifest.

The [final matrix](DM8_FINAL_QUALIFICATION_MATRIX.md) records the reused
and unavailable capabilities and the operational dependencies. This
delivery stops at independent offline qualification.
