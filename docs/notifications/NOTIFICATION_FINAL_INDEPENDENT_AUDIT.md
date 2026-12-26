# Notification Delivery final independent audit

This is the preserved **failing-before audit of 5e7c717**, not a verdict on the
subsequent owner-authorized v2 implementation. Current candidate evidence and
remaining gates are in [the final qualification matrix](NOTIFICATION_FINAL_QUALIFICATION_MATRIX.md)
and [worker implementation report](NOTIFICATION_WORKER_LIFECYCLE_IMPLEMENTATION_REPORT.md).
The original findings, counts and stop decision below remain historical evidence.

Date: 2026-12-26. Verdict: **BLOCKED / NOT QUALIFIED**.

This audit reproduces defects; it does not report a corrected implementation.
The owner request requires stopping when a safe ND-V09 solution needs a broader
architecture/governance decision. That stop condition is reached. No application
source, existing regression assertion, dependency, database schema or risk
contract has been changed. The proposed decision is
[ND-ADR-001 v1](ND_ADR_001_BLOCKING_WORKER_LIFECYCLE_PROPOSAL.md).

## Reviewed source and authority

Worktree: `TRISHUL-V2-notification-delivery`; branch:
`feature/notification-delivery`; source checkpoint:
`5e7c7171a689935d86a39d0c5cadc85cee8892bb`; consolidated baseline:
`eb60f493d304a03419e8dfd3364adc8162a50f59`.
HEAD matched the requested checkpoint. Initially only the previous review ZIP
was untracked. Existing commits and review evidence remain intact.
Local counterexample/evidence commit:
`e9c854b88b6506981f1b082ee4f5249b9561b7cb`. The subsequent report commit is
identified exactly in the regenerated archive's `review/provenance.json`.

The task is the separately authorized Notification Delivery final offline
safety/correctness qualification, with no development phase promotion.
AGENTS.md, the master blueprint, roadmap, project status, architecture register,
migration policy, HANDOFF and notification designs/reviews were inspected.
Historical review reports are evidence rather than governing instructions.
Their “all remediated” statements are contradicted by current runtime evidence.

Affected contracts for any future correction are `DeliveryProviderPort.deliver`
timeout/cancellation behavior, `DeliveryAttempt` outcomes, trusted recipient
routing, provider filters, credential diagnostics, and SQLite claim ownership.
Financial authority, SHIVA, protection and trading paths are outside this task.
Planned checks were synthetic provider counterexamples, manager/SQLite ownership,
existing notification unit/integration and relevant offline launcher regression,
strict package-wide typing, Ruff, dependency/import provenance and pip check.

## Reproduced findings and acceptance matrix

All source paths below are under `src/trishul/notification_system/`.
All new test names below refer to
`tests/qualification/notification_system/test_nd_v_counterexamples.py`.
Raw results: [failing-before](evidence/nd-v-gate/failing-before-5e7c717.txt).
**Every reproduced finding remains OPEN. There is no passing-after run.**

| ID | Independently reproduced result | Owning source | Test reference | Acceptance |
|---|---|---|---|---|
| ND-V01 | Valid `alerts.example.test` rejected before mocked DNS is consulted | `providers/webhook.py:104`, `:124`, `:227` | `test_nd_v01_valid_dns_hostname_is_accepted` | FAIL; full DNS/IP/TLS matrix deferred |
| ND-V02 | P0 Guardian alert rejected with provider minimum P3; authoritative ordering is P0 most urgent through P4 least urgent | `contracts/types.py:42`, `services/routing.py:29`, `providers/webhook.py:584` | `test_nd_v02_p0_guardian_alert_passes_p3_threshold` | FAIL; full provider/category/priority matrix deferred |
| ND-V03 | Native HTTP 200 status followed by body-read timeout becomes unknown | `providers/webhook.py:392`, `:459`, `:643` | `test_nd_v03_confirmed_200_survives_body_timeout` | FAIL; closure/oversize/cleanup matrix deferred |
| ND-V04 | Same-host recipients with HTTP scheme, different port, different path or query all pass authorization and send to configured destination | `providers/webhook.py:536` | `test_nd_v04_full_destination_mismatch_rejected` (4 cases) | FAIL; before-credential-resolution matrix deferred |
| ND-V05 | Three IPv4 documentation networks and IPv6 multicast pass IP helper; failed TLS wrapping leaks the raw synthetic socket | `providers/webhook.py:104`, `:212` | `test_nd_v05_nonpublic_destination_is_blocked` (4 cases); `test_nd_v05_tls_failure_closes_partial_socket` | FAIL; full special-use/mixed DNS matrix deferred |
| ND-V06 | Synthetic credential-resolution canary appears in constructor exception and formatted traceback | `providers/telegram.py:128`; similar constructor/chain surfaces in SMTP/webhook | `test_nd_v06_constructor_traceback_does_not_expose_secret` | FAIL; exhaustive encoded/short/URL/log/persistence surface audit deferred |
| ND-V07 | Native Telegram response `{"ok":true}` fabricates confirmed acceptance without message evidence | `providers/telegram.py:282` | `test_nd_v07_incomplete_ack_does_not_confirm_acceptance` | FAIL; malformed/wrong-chat/type matrix deferred |
| ND-V08 | One HTTP 503 increments `_unknowns` twice | `providers/webhook.py:483`, `:647`; metrics at `:701` omit unknowns | `test_nd_v08_one_503_counts_one_unknown` | FAIL; concurrent/classification/cancellation matrix deferred |
| ND-V09 | Outer timeout finalizes the claim while worker can send; cancelled original worker sends after another manager recovers its expired claim | `services/dispatch.py:296`; `services/sqlite_persistence.py:562`, `:612`; providers' `to_thread` calls | `test_nd_v09_timeout_retains_claim_until_worker_cannot_send`; `test_nd_v09_cancelled_worker_cannot_send_after_recovery` | FAIL / DECISION REQUIRED; no hard total deadline demonstrated |
| ND-V10 | Existing unit/integration suites remain green despite the above counterexamples; reproducible audit and complete notification source package supplied | Existing `test_external_providers.py`, new qualification file and package manifest | 216 unit + 16 integration passed; 17 new safety assertions failed, 2 transport controls passed | PARTIAL evidence only; passing-after and full end-to-end provider matrix deferred |

The ND-V05 tests establish unsafe helper classification, not an actual packet
sent to a non-public address. The ND-V06 value is synthetic, not a real secret.
The ND-V09 tests establish local native request transmission after recovery,
not acceptance by a real provider, an overlapping retry, or a real process
restart. The second manager did **not** resubmit: existing pending-attempt
recovery retained unknown and prevented that duplicate path. This useful
invariant is preserved but does not prove termination or ownership safety.

## Why ND-V09 stops implementation

The port returns a receipt or exception with no termination acknowledgement.
The dispatcher treats cancellation of a thread await as completion of local
waiting, while the blocking worker retains its ability to submit. SQLite can
fence writes but cannot revoke that worker's socket. A terminal save removes
the lease; independent five-minute expiry also allows recovery without proof
that the old worker is quiescent.

Shielding and waiting can retain ownership but cannot by itself satisfy the
mandatory hard total deadline. Credential resolution and DNS expose no bounded
termination contract; socket timeouts reset across operations and do not bound
the complete lifecycle. A smaller outer timeout cannot kill a running Python
thread. No bounded global admission protocol is demonstrated for provider calls
after abandoned waits. Webhook `health_check` connects synchronously on the
event loop. These are source findings; no performance benchmark was run.

Satisfying all criteria requires a reviewed lifecycle decision: cancellable
resolution/I/O with worker-quiescence evidence, or a terminable isolation
boundary, or an explicit revision of the hard deadline criterion. The existing
manager/outbox must remain authoritative in all cases. No alternative is
silently adopted here. The owner's explicit stop rule and AGENTS.md requirement
for an approved architecture decision prevent implementing such a boundary or
relaxing the criterion in this audit.

## Verification actually completed

Dedicated executable:
`.venv314/Scripts/python.exe`, CPython **3.14.11**, MSC 64-bit Windows build.
[Provenance](evidence/nd-v-gate/provenance.json) records the exact executable,
version, worktree imports, lock digest and dependency inventory. Notification
provider/contracts/ports/manager/routing/dispatch/persistence imports all resolve
inside this worktree's `src`.

| Check | Actual result | Raw evidence under `evidence/nd-v-gate/` |
|---|---|---|
| New safety counterexamples plus native transport controls | **17 failed, 2 passed**, no setup errors, no skips/xfails | `failing-before-5e7c717.txt` |
| Full existing notification unit suite | **216 passed** | `pytest-unit.txt` |
| Full existing notification integration suite | **16 passed** | `pytest-integration.txt` |
| Relevant existing offline application regression | **9 passed**, source imports include worktree `research/backtesting` | `pytest-application.txt` |
| Strict mypy over whole notification package | Passed, **33 source files** | `mypy-notification.txt` |
| Ruff over notification source/tests and new harness | Passed | `ruff-source-tests.txt`, `ruff-final-new-files.txt` |
| Ruff formatting check | Passed, **41 files** in original complete selection; changed harness rechecked | `ruff-format-source-tests.txt`, `ruff-format-final-new-files.txt` |
| pip check | Passed, “No broken requirements found” | `pip-check.txt` |
| Exact locked environment | **FAIL: 19/24 locked distributions match** | `provenance.json` |
| Passing-after remediation | **NOT RUN: no implementation changed** | This stop record |

Four locked distributions are absent: `duckdb==2.0.1`, `pyarrow==26.0.1`,
`tzdata==2026.6`, `setuptools==84.2.1`. Installed `pygments==2.21.1` differs
from locked `2.21.0`. No packages were installed or altered. Passing `pip check`
does not certify the lock: this environment does not have the project
distribution installed to make all project requirements visible to that check.
Application regression is a bounded **source** run, not installed-wheel proof.

Initial harness/setup and application-import failures are retained and explained
in [harness accounting](evidence/nd-v-gate/HARNESS_ATTEMPTS.md). They are excluded
from the valid defect count. No failed/skipped/deferred case is relabeled as a
successful qualification.

## Transport fidelity and limits

The new fixtures retain the actual stdlib HTTPConnection, HTTPSConnection and
HTTPResponse implementations, the actual provider methods, and the webhook
pinned-connect closure. Synthetic socket byte streams replace network sockets;
the TLS wrapper checks `check_hostname` and `CERT_REQUIRED` and records SNI.
Native webhook POST and complete Telegram message-response controls pass.
The ownership tests use real temporary SQLite persistence and two real managers.
All temporary SQLite handles and gated fixture workers are closed on normal
test cleanup. The corrected setup also cleans up on barrier failure.

This is not a real TLS handshake/certificate-mismatch test, provider-server
delivery proof, physical process crash/restart test, durability qualification,
resource stress test or complete ND-V01–V10 acceptance matrix. Those remain
deferred after the decision gate. No real credentials or external requests are
used. No P7.7 workloads, other worktrees, dependency installs, push or merge.

## Routing observations requiring follow-up

The existing contract/routing order is unambiguous: smaller P number means more
urgent. Webhook uses the opposite comparison. Telegram and SMTP do not enforce
their common provider config `min_severity`/`categories` fields in `deliver`.
Routing recipient filters use the correct comparison, but explicitly listed
policy recipients also need the requested complete matrix; no parity claim is
made. Emergency notification routing must not change Guardian's independent
financial/protective authority.

Telegram intentionally accepts multiple addresses from trusted RecipientConfig
routing rather than restricting everything to its default chat. SMTP config
documents its list as additional to trusted routing recipients. Replacing
either with a default-only allowlist would break legitimate multi-recipient
operation. The durable dispatcher checks membership, enablement, provider and
prior route hash; a complete authorization/filter audit remains deferred.

## Next gate

Owner resolution of ND-ADR-001 and the dedicated environment's lock mismatch,
then explicitly resumed remediation and independent qualification. This package
is a **blocked audit checkpoint**, not the requested corrected implementation.
No production readiness, external exactly-once guarantee or phase promotion.
