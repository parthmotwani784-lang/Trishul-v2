# DM-3 independent review remediation

Review checkpoint `f3b1264`. Frozen DM-1/DM-2 foundation `5f6f411`.
The owner subsequently authorized the R04 extension. See the
[durable recovery qualification report](DM3_DURABLE_RECOVERY_QUALIFICATION_REPORT.md).
The [before-fix log](docs/qualification/dm3-remediation/failing-before.txt)
records the three independent findings reproduced on CPython 3.14.11.

| Finding | Remediation and evidence |
|---|---|
| R01 | DM-3 checks current shared metadata and synthetic provider availability during validation, approval request, positive approval and application under the command writer lock. It binds reference, account, purpose, provider and version. A rejected reference yields a fixed response and audit marker. Revocation before validation, approval and application refuses advancement. Negative approval can still reject the configuration. |
| R02 | The application receipt becomes unknown and holds the configuration lane when acknowledgement is lost. The journal reclassifies legacy recorded receipts with an explicitly unknown application result. A conflicting legacy hold prevents journal startup. Missing or foreign proof does not release the hold. Verified HTTPS tests exercise original authority evidence for applied, rejected and not-applied outcomes. The original key replays the same receipt ID and reflects the authoritative result after reconciliation. |
| R03 | Sessions bind the exact login record and verifier used at login alongside the principal and grant epoch. Replacement invalidates existing sessions even at the same epoch. Tests cover rotation, grant changes, reauthentication, logout and consumption of one challenge by simultaneous login attempts. |
| R04 | The credential account hold remains in force across a lost shared operation acknowledgement. The [proposed ADR](DM3_CREDENTIAL_OPERATION_CORRELATION_ADR.md) records the separate approval needed for durable shared correlation. |
| R05 | Verified loopback HTTPS tests cover revocation and recovery inspection, positive and negative approval, interrupted bodies, response loss after a durable draft, original application proof, connection and TLS handshake saturation, command worker saturation and queued cancellation. Running workers retain their slots after a timeout and shutdown remains pending until they quiesce. Temporary journals cover capacity with replay and hold retention, corrupt header refusal and rollback of interrupted completion. |

The [endpoint acceptance matrix](DM3_ENDPOINT_ACCEPTANCE_MATRIX.md) links
these cases to scope, framing, time-window, throttle and redaction
regressions. The [final qualification report](DM3_FINAL_QUALIFICATION_REPORT.md)
records source and installed results. The [remaining integration gates](DM3_REMAINING_INTEGRATION_GATES.md)
record the outstanding approval and recovery requirements.
