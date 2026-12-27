# DM-3 recovery qualification evidence

The subsequent R04 extension qualifies credential operation correlation and
management receipt recovery across an abrupt process exit. See the
[durable recovery qualification report](DM3_DURABLE_RECOVERY_QUALIFICATION_REPORT.md).
The evidence below describes the earlier remediation checkpoint.

The SQLite journal commits a dispatch claim before the domain call and uses an occupied-lane constraint across principals and keys. Replay compares a keyed tag over target, original precondition and command input. The dispatcher checks current authority before looking up the receipt and rechecks it before dispatch. A recorded replay does not depend on the current ETag.

Tests restarted the journal after actual subprocess exit before claim, after claim, after the frozen configuration store committed a draft and after receipt recording. They verify retained uncertainty, preservation of the original operation and refusal of a competing claim. The remediation run refused a corrupt journal, verified capacity without eviction or hold loss, and verified transaction rollback across receipt and resource publication. Physical storage exhaustion and interrupted native provider effects remain open.

The HTTPS executor cancels a queued future when possible. An already running command retains its worker and the dispatcher retains its writer lock until the call returns. The response reports an unknown outcome and shutdown waits for worker quiescence. An explicit ownership key permits reopening a management-created disposable workspace. A child process was refused while the parent held its lock, and the parent recovered the same account handles on reopen.

Verified HTTPS preserved the original configuration receipt after an application acknowledgement was lost. The original authority supplied applied, rejected and not-applied evidence. Missing or invalid evidence left the hold in force. A second test dropped the HTTP response after a durable draft and replay recovered that receipt. Outcome evidence and synthetic provider entries still live in memory. Durable credential operation correlation and recovery if the process exits between shared reconciliation and management receipt completion remain open. See the [proposed ADR](DM3_CREDENTIAL_OPERATION_CORRELATION_ADR.md).
