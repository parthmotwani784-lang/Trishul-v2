# Notification Delivery — Provider Qualification

## Current ND-ADR-001 v2 result — corrected offline review candidate

Owner selection of Alternative 3 resolved the architecture decision blocker.
The bounded terminable worker boundary and ND-V01–V08 corrections are now
implemented. The [final qualification matrix](NOTIFICATION_FINAL_QUALIFICATION_MATRIX.md)
and [worker implementation report](NOTIFICATION_WORKER_LIFECYCLE_IMPLEMENTATION_REPORT.md)
supersede historical blanket claims and the earlier blocked disposition below.

Windows synthetic provider/lifecycle/actual termination/guarded recovery checks
pass **513 tests** (232 existing + 281 added qualification cases), with **9**
separate application regressions. No skips/xfails on this Windows run.
CPython 3.14.11, exact 24/24 dependency inventory,
worktree imports, strict mypy, Ruff/format, pip check and installed-wheel
notification hash/process checks are recorded in `evidence/nd-v-final/`.
No skipped/unverified requirement is counted as passed. The original 17-failure,
2-control counterexamples and all prior evidence remain unchanged.

Linux runtime, operational DM-1 credential adapter, mixed-version active-store
migration, physical durability, real providers, host load and production remain
open. No real delivery, secret/native-store mutation, broker operation, push,
merge, phase promotion or external exactly-once claim. Owner independent offline
implementation review is the next gate.

## Historical qualification entries (preserved)

## 2026-12-26 ND-V01–V10 superseding qualification result

**BLOCKED / NOT QUALIFIED.** The historical qualification text below is
preserved as prior evidence; its blanket remediation/ownership/redaction claims
are superseded by the [final independent audit](NOTIFICATION_FINAL_INDEPENDENT_AUDIT.md).
Source remains at `5e7c7171a689935d86a39d0c5cadc85cee8892bb`.

New native-transport counterexamples: **17 failed, 2 passed**, no skips/xfails.
Existing notification unit/integration: **216 + 16 passed**. Relevant offline
launcher regression: **9 passed**. Strict mypy over all 33 notification source
files, Ruff, formatting and pip check passed. CPython 3.14.11 and worktree import
paths verified. Exact locked environment **failed**: 19/24 distributions match;
four are absent and Pygments differs. No installation was performed.

ND-V09 reproduces ownership finalization before worker quiescence, plus late
transmission after cancellation and expired-claim recovery. The requested stop
condition applies. See [ND-ADR-001 v1](ND_ADR_001_BLOCKING_WORKER_LIFECYCLE_PROPOSAL.md)
for the unapproved lifecycle/deadline decision and
[the remediation report](NOTIFICATION_ND_V01_V10_REMEDIATION_REPORT.md) for all
unimplemented corrections and deferred acceptance coverage. No application source
was changed, and no passing-after remediation evidence exists.

The regenerated review ZIP is a blocked audit package. No production readiness,
phase promotion, push, merge, external delivery, or external exactly-once claim.

## Historical qualification (preserved)

**Workstream:** Notification Delivery (A5/A6 + independent review remediation ND-F + ND-R)
**Branch:** feature/notification-delivery
**Baseline:** eb60f49 (origin/main reviewed consolidated baseline)
**Date:** 2026-12-26
**Status:** Complete — all verification green (ND-F and ND-R remediation applied)

## Test results

Interpreter: Python 3.14.11 (venv `.venv314\Scripts\python.exe`)
Env: `unset VIRTUAL_ENV; export PYTHONPATH=src; export PATH="$PWD/.venv314/Scripts:$PATH"`

| Check | Command | Result | Evidence |
|---|---|---|---|
| External provider tests | `pytest tests/unit/notification_system/test_external_providers.py` | 109 passed | `docs/notifications/evidence/pytest_final_remediation.txt` |
| Full notification suite | `pytest tests/unit/notification_system/ tests/integration/notification_system/` | 232 passed | `docs/notifications/evidence/pytest_final_remediation.txt` |
| Ruff lint | `ruff check src/trishul/notification_system/providers/ tests/unit/notification_system/test_external_providers.py tests/integration/notification_system/` | 0 issues | `docs/notifications/evidence/ruff_final_remediation.txt` |
| Ruff format | `ruff format --check src/trishul/notification_system/providers/ tests/unit/notification_system/test_external_providers.py tests/integration/notification_system/` | 10 files formatted | `docs/notifications/evidence/ruff_format_final_remediation.txt` |
| Strict mypy | `mypy --strict --python-version 3.14 src/trishul/notification_system/providers/` | No issues | `docs/notifications/evidence/mypy_final_remediation.txt` |
| pip check | `pip check` | No broken requirements | `docs/notifications/evidence/pip_check_final_remediation.txt` |

## Test inventory (109 cases)

`tests/unit/notification_system/test_external_providers.py` — three classes, synthetic transports/disposable fixtures, no real external delivery, no real credentials:

**TestTelegramProvider** (39 cases)
- Success returns success attempt with message_id
- HTML escaping applied to message (`html.escape(text, quote=False)`: `&`→`&amp;`, quotes not escaped)
- Default chat ID used when recipient address empty
- Oversized message raises PayloadTooLargeError
- Rate limit 429 is retryable unavailable with retry_after
- Invalid credentials 401 → ProviderConfigurationError
- Forbidden 403 → ProviderConfigurationError
- Invalid recipient 400 → RecipientNotFoundError
- Other 4xx → definitive DeliveryError (retryable=False)
- Server error 5xx → unknown (RuntimeError, not retried) [ND-R03]
- Malformed JSON response → unknown (RuntimeError, not definitive rejection) [ND-R03]
- Connect timeout before dispatch → retryable
- Ambiguous timeout after possible dispatch → unknown (RuntimeError, no retry) [ND-R03]
- Lost acknowledgement → unknown not retried
- Bounded response reads (read(max+1)) in _send_sync and _get_me_sync [ND-R09]
- Missing credential reference → ProviderConfigurationError
- Secret redaction in errors and metrics [ND-R07]
- Response data redacts chat_id
- Stable delivery identity: notification ID + provider + destination + attempt [ND-F09]
- Multiple destinations delivered independently
- Destination authorization: recipient.provider matches provider [ND-F13/ND-R04]
- Provider isolation when sibling fails
- Concurrent delivery attempts complete
- Duplicate identity for same notification and attempt
- Validate recipient structure
- Restart recovery: new instance recovers
- Health check calls getMe
- Delivery failure does not block producer
- Max message chars respected at 4096 limit
- Credential resolution at delivery time, call-local [ND-F10]
- Credential replacement/revocation between deliveries [ND-F10]

**TestSmtpEmailProvider** (27 cases)
- Successful send returns success attempt
- SSL_TLS uses SMTP_SSL directly
- PLAINTEXT mode uses plain connection (warning logged)
- EHLO before STARTTLS negotiation; failed EHLO rejected [ND-F01]
- STARTTLS not advertised → ProviderConfigurationError (no silent downgrade) [ND-F01]
- Final DATA response code inspected: 2xx=success, 4xx=retryable, 5xx=definitive [ND-R02]
- Timeout during DATA → unknown (RuntimeError, not retried) [ND-R02]
- Recipient 550 → RecipientNotFoundError
- Auth failure 535 → ProviderConfigurationError
- Transient 4xx before data → retryable unavailable
- Transient 4xx after data → retryable unavailable
- Permanent 5xx after data → definitive DeliveryError
- Connect timeout before dispatch → retryable
- TLS failure → ProviderConfigurationError
- Missing credential reference → ProviderConfigurationError
- Oversized message → PayloadTooLargeError
- Multiple recipients each delivered independently
- Stable delivery identity: notification ID + provider + destination + attempt [ND-F09]
- Destination authorization: recipient.provider matches provider [ND-F13/ND-R04]
- Provider isolation when sibling fails
- Concurrent delivery attempts complete
- Duplicate identity for same notification and attempt
- Validate recipient structure
- Restart recovery: new instance recovers
- Health check connects and quits
- Health check false on connection error
- Delivery failure does not block producer
- Credential resolution at delivery time, call-local [ND-F10]
- Secret redaction in error diagnostics [ND-R07]

**TestWebhookProvider** (43 cases)
- Successful post returns success attempt
- No auth omits Authorization header
- Basic auth uses base64 header
- Missing credential with auth → ProviderConfigurationError
- Unsafe HTTP destination rejected at construction
- Redirect 3xx → ProviderConfigurationError, no follow [ND-F07/F08]
- Forbidden 403 → ProviderConfigurationError
- Not found 404 → ProviderConfigurationError
- Rate limit 429 → retryable unavailable with retry_after
- Other 4xx → definitive DeliveryError
- Server error 5xx → unknown (RuntimeError, not proven non-delivery) [ND-R03]
- Connect timeout before dispatch → retryable
- Ambiguous timeout after possible dispatch → unknown [ND-R03]
- Oversized response bounded read [ND-R09]
- 2xx acceptance preserved when body read fails [ND-R06]
- Malformed JSON response → success not rejection
- Secret redaction in error text [ND-R07]
- Multiple destinations delivered independently
- Destination authorization: recipient hostname must match configured endpoint [ND-R04]
- Provider isolation when sibling fails
- Concurrent delivery attempts complete
- Duplicate identity for same notification and attempt [ND-R10]
- Validate recipient structure
- Restart recovery: new instance recovers
- Health check posts ping and interprets status
- Health check: TCP+TLS connect only, no POST payload [ND-F12]
- Delivery failure does not block producer
- HTTPSConnection constructed without server_hostname kwarg [ND-R01]
- Connects to validated IP, preserves hostname for SNI/cert [ND-R01/ND-F07/F08]
- IP validation: IPv4, IPv6, mapped, multicast, loopback, private, link-local [ND-R05]
- Exactly-once accounting: _unknowns separate from _failures [ND-R10]
- Credential resolution at delivery time, call-local [ND-F10]
- No raw response bodies or exception text in diagnostics [ND-R07]

## Qualification notes

- No real external delivery: Telegram, SMTP, and webhook tests inject synthetic/disposable transports (monkeypatched `http.client.HTTPSConnection` / `smtplib.SMTP`).
- No real credentials: `SyntheticCredentialResolver` with synthetic references; secrets never logged or asserted in plaintext.
- Secret redaction verified in errors, metrics, and response_data for all three providers (ND-R07).
- Unknown-outcome (ambiguous timeout) verified as `RuntimeError`, not retried, for all three providers (ND-R03).
- Generic HTTP 5xx → `RuntimeError` unknown, not `ProviderUnavailableError` retryable (ND-R03).
- SMTP final DATA response code inspected; 2xx=success, 4xx=retryable, 5xx=definitive (ND-R02).
- Webhook HTTPS connection constructed without unsupported `server_hostname` kwarg; connects to validated IP; hostname preserved for SNI/cert (ND-R01).
- Webhook 2xx acceptance preserved even when body read fails (ND-R06).
- Webhook recipient hostname must match configured endpoint; mismatch → `ProviderConfigurationError` before dispatch (ND-R04).
- IP validation: ipaddress-based canonical classification; IPv4-mapped IPv6 normalized; loopback/private/link-local/multicast/reserved/unspecified rejected (ND-R05).
- Bounded response reads: `response.read(max+1)` in Telegram; `WEBHOOK_MAX_RESPONSE_BYTES` in webhook (ND-R09).
- Exactly-once accounting: `_unknowns` separate from `_failures` in all three providers (ND-R10).
- No `asyncio.wait_for`/`asyncio.timeout` around `asyncio.to_thread`; bounded per-operation timeouts; durable ownership of uncertain effects (ND-R08).
- Health checks: TCP+TLS connect only, no POST payload, no external notification action (ND-F12/ND-R08).
- Existing manager defaults unchanged; notification failure does not block the synthetic producer; full notification lifecycle regression (232 tests) passes.
- `providers/credentials.py` tracked in git (force-added; matched `.gitignore` `credentials.*` pattern — it is a source file, not credential data) (ND-R11).

## Remaining external qualification requirements

These are explicitly **out of scope** for this offline implementation and remain gated for owner authorization:

- Real Telegram message delivery (production bot token, real chat)
- Real SMTP email delivery (production SMTP host, credentials, mailbox)
- Real webhook delivery to external HTTPS endpoints
- Production credential-store integration (beyond `SyntheticCredentialResolver`)
- Dashboard Management screens for save/enable/health/test-notification (typed config interfaces only, no UI)
- Network egress through production firewalls / proxy
- Load/performance qualification at production volume
- External notification idempotency and uncertain-effect reconciliation (open acceptance gates inherited from baseline)

## Provider-specific limitations (documented)

| Provider | Limitation |
|---|---|
| Telegram | No idempotency key for `sendMessage`; acceptance = queued by Telegram, not read by recipient; unknown outcomes not retried (may duplicate on retry); bounded response reads enforced |
| SMTP | Server acceptance is not proof of final mailbox delivery; per-recipient rejection is transactional; final DATA response code inspected before reporting outcome |
| Webhook | No response body parsing (bounded read, body not retained); acceptance = HTTP 2xx at endpoint only; no end-to-end delivery confirmation; recipient hostname must match configured endpoint |

## Source and import provenance

- New providers implement `DeliveryProviderPort` (`ports/provider.py`) and raise the `DeliveryError` hierarchy (`ports/provider.py:86-182`).
- Credentials resolved via `CredentialResolver`/`SyntheticCredentialResolver`/`CredentialUnavailableError` (`providers/credentials.py`).
- Config models in `providers/config.py` use pydantic (already locked; no new dependency).
- Stdlib only for network: `http.client`/`urllib.parse`, `smtplib`, `ssl`, `asyncio`, `socket`, `html`, `json`, `logging`, `base64`, `ipaddress`.
- Trishul and ROLEX preserved unchanged; no code copied from external legacy implementations.
- Import provenance: all providers import from existing contracts unchanged; `providers/credentials.py` tracked as source (ND-R11).
