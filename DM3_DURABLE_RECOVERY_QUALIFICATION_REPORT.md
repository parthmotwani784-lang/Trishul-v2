# DM-3 durable credential recovery qualification

The DM3-R06 follow-up verifies that a reservation's provider destination
stays distinct during staging and that dispatch consumes the exact
reservation once. See the [correction report](DM3_CREDENTIAL_RESERVATION_CORRECTION_REPORT.md).

The owner accepted R01–R03 and the prior R05 evidence at `da7af6d` and
authorized the R04 extension. The historical DM-1/DM-2 baseline is
`5f6f411`. The agreed architecture is recorded in the
[credential operation correlation ADR](DM3_CREDENTIAL_OPERATION_CORRELATION_ADR.md).

## Restart and authorization evidence

The integration tests execute synthetic management commands in a subprocess,
then exit without unwinding resources. The parent reopens the exclusively
owned disposable workspace. Provider-boundary fixtures persist only an
observed effect verdict and opaque target. Recovery tests replace provider
read, write and delete with failures to detect any provider access, and check
the persisted database files for the synthetic fixture secret. Historical
success evidence establishes the original outcome. Current credential
availability still requires the existing live provider check.

| Boundary | Observed after reopen |
|---|---|
| Management claim before shared reservation, or successful reservation before dispatch | Original receipt remains unknown. Replay and competing credentials requests retain the hold. |
| Provider call or successful provider effect without a qualifying durable milestone | Original receipt remains held. Provider presence or an isolated fixture acknowledgement is insufficient. |
| Replacement metadata published with matching staged rotation | The exact rotation receipt can recover its staged handle. Confirmed handover is a separate outcome. |
| Revocation or handover metadata written before terminal shared status | Receipt remains held. Reconciliation cannot infer terminal retirement from one durable update. |
| Revocation or handover protection verified, and handover fence committed before delete | Original receipt stays held. Recovery does not execute retirement. |
| Terminal native write, staged replacement, revocation or confirmed handover before the shared result is recorded | Scoped reconciliation verifies the original operation and recovers the original receipt. |
| Shared acknowledgement persisted before the management receipt | The original receipt and its result can be recovered without another provider call. |
| Shared reconciliation persisted and the recovering process exits before management completion | A further restart recovers the same receipt. Handle publication and hold release share the management transaction. |

Concurrent shared reservations using the same identity and conflicting
bindings produced exactly one successful write. Separate cases exercised
competing workspace ownership, revoked authorization context, foreign
protection evidence, wrong account, purpose and action, current grant
withdrawal, cross-principal refusal and legacy unknown receipt retention.
A verified HTTPS request performed recovery after the reconciliation crash.

The 24 added cases ran alongside all 55 previously qualified DM-3 tests.
The historical 409 DM-1/DM-2 tests and their prior review evidence remain
unchanged. Candidate `e6748cf2b0b5e513a4808024f4775038e9198979` passed
608 source and 610 actual installed-wheel tests on CPython 3.14.11,
including both installed probes and 120 dashboard and contract cases.
Strict mypy, Ruff lint and format, locked bundle verification and installed
dependency checks passed. Two locked builds matched SHA-256
`0804da5889829a71dc18140f75826ebdb302ab415eb95130dd6cfd089921dab5`.
Isolated imports resolved inside the disposable installation and matched
wheel bytes. The review ZIP carries raw evidence under
`review/qualification/` alongside the prior remediation evidence.

## Limits

The synthetic provider keeps usable secrets in memory. This extension
recovers historical evidence and never reconstructs a secret. Ambiguous
legacy, partial and missing-reservation cases stay held. Native provider
behavior and durable production protection authorities require separate
qualification. Configuration application recovery remains governed by
the accepted DM-3 remediation and its documented cross-store limitation.
