# Notification Delivery — Provider Qualification

**Workstream:** Notification Delivery (A5/A6 + independent review remediation)
**Branch:** feature/notification-delivery
**Baseline:** eb60f49 (origin/main reviewed consolidated baseline)
**Date:** 2026-12-26
**Status:** Complete — all verification green (remediation applied)

## Test results

Interpreter: Python 3.14.11 (venv `.venv314\Scripts\python.exe`)
Env: `unset VIRTUAL_ENV; export PYTHONPATH=src; export PATH="$PWD/.venv314/Scripts:$PATH"`

| Check | Command | Result | Evidence |
|---|---|---|---|
| External provider tests | `pytest tests/unit/notification_system/test_external_providers.py` | 72 passed | `docs/notifications/evidence/pytest_external_providers.txt` |
| Full notification suite | `pytest tests/unit/notification_system/ tests/integration/notification_system/` | 232 passed | `docs/notifications/evidence/pytest_remediation.txt` |
| Ruff lint | `ruff check src/trishul/notification_system/providers/ tests/unit/notification_system/test_external_providers.py tests/integration/notification_system/` | 0 issues | `docs/notifications/evidence/ruff_remediation.txt` |
| Strict mypy | `mypy --strict --python-version 3.14 src/trishul/notification_system/providers/` | No issues | `docs/notifications/evidence/mypy_remediation.txt` |
| pip check | `pip check` | No broken requirements | `docs/notifications/evidence/pip_check_remediation.txt` |

## Test inventory (72 cases)

`tests/unit/notification_system/test_external_providers.py` — three classes, synthetic transports/disposable fixtures, no real external delivery, no real credentials:

**TestTelegramProvider** (29 cases)
- Success returns success attempt with message_id
- HTML escaping applied to message (`html.escape(text, quote=False)`: `&`→`&amp;`, quotes not escaped)
- Default chat ID used when recipient address empty
- Oversized message raises PayloadTooLargeError
- Rate limit 429 is retryable unavailable
- Invalid credentials 401 → ProviderConfigurationError
- Forbidden 403 → ProviderConfigurationError
- Invalid recipient 400 → RecipientNotFoundError
- Other 4xx → definitive DeliveryError (retryable=False)
- Server error 5xx → retryable unavailable
- Malformed JSON response → definitive rejection
- Connect timeout before dispatch → retryable
- Ambiguous timeout after possible dispatch → unknown (RuntimeError, no retry)
- Lost acknowledgement → unknown not retried
- Missing credential reference → ProviderConfigurationError
- Secret redaction in errors and metrics
- Response data redacts chat_id
- Multiple destinations delivered independently
- Provider isolation when sibling fails
- Concurrent delivery attempts complete
- Duplicate identity for same notification and attempt
- Validate recipient structure
- Restart recovery: new instance recovers
- Health check calls getMe
- Delivery failure does not block producer
- Max message chars respected at 4096 limit

**TestSmtpEmailProvider** (21 cases)
- Successful send returns success attempt
- SSL_TLS uses SMTP_SSL directly
- PLAINTEXT mode uses plain connection (warning logged)
- STARTTLS not advertised → ProviderConfigurationError (no silent downgrade)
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
- Provider isolation when sibling fails
- Concurrent delivery attempts complete
- Duplicate identity for same notification and attempt
- Restart recovery: new instance recovers
- Validate recipient structure
- Health check connects and quits
- Health check false on connection error
- Delivery failure does not block producer

**TestWebhookProvider** (22 cases)
- Successful post returns success attempt
- No auth omits Authorization header
- Basic auth uses base64 header
- Missing credential with auth → ProviderConfigurationError
- Unsafe HTTP destination rejected at construction
- Redirect 3xx → ProviderConfigurationError, no follow
- Forbidden 403 → ProviderConfigurationError
- Not found 404 → ProviderConfigurationError
- Rate limit 429 → retryable unavailable with retry_after
- Other 4xx → definitive DeliveryError
- Server error 5xx → retryable unavailable
- Connect timeout before dispatch → retryable
- Ambiguous timeout after possible dispatch → unknown
- Oversized response bounded read
- Malformed JSON response → success not rejection
- Secret redaction in error text
- Multiple destinations delivered independently
- Provider isolation when sibling fails
- Concurrent delivery attempts complete
- Duplicate identity for same notification and attempt
- Restart recovery: new instance recovers
- Validate recipient structure
- Health check posts ping and interprets status
- Delivery failure does not block producer

## Qualification notes

- No real external delivery: Telegram, SMTP, and webhook tests inject synthetic/disposable transports (monkeypatched `http.client.HTTPSConnection` / `smtplib.SMTP`).
- No real credentials: `SyntheticCredentialResolver` with synthetic references; secrets never logged or asserted in plaintext.
- Secret redaction verified in errors, metrics, and response_data for all three providers.
- Unknown-outcome (ambiguous timeout) verified as `RuntimeError`, not retried, for all three providers.
- SSRF protection verified: HTTP scheme and private/link-local/loopback/metadata hosts rejected at webhook construction.
- STARTTLS-not-advertised → ProviderConfigurationError (no silent TLS downgrade).
- Bounded request/response reads verified; oversized → PayloadTooLargeError / ProviderUnavailableError.
- Existing manager defaults unchanged; notification failure does not block the synthetic producer; full notification lifecycle regression (179 tests) passes.

## Remaining external qualification requirements

These are explicitly **out of scope** for this offline implementation and remain gated for owner authorization:

- Real Telegram message delivery (production bot token, real chat)
- Real SMTP email delivery (production SMTP host, credentials, mailbox)
- Real webhook delivery to external HTTPS endpoints
- Production credential-store integration (beyond `SyntheticCredentialResolver`)
- Dashboard Management screens for save/enable/health/test-notification (typed config interfaces only, no UI)
- Network egress through production firewalls / proxy
- Load/performance qualification at production volume

## Provider-specific limitations (documented)

| Provider | Limitation |
|---|---|
| Telegram | No idempotency key for `sendMessage`; acceptance = queued by Telegram, not read by recipient; unknown outcomes not retried (may duplicate on retry) |
| SMTP | Server acceptance is not proof of final mailbox delivery; per-recipient rejection is transactional |
| Webhook | No response body parsing (stored as-is); acceptance = HTTP 2xx at endpoint only; no end-to-end delivery confirmation |

## Source and import provenance

- New providers implement `DeliveryProviderPort` (`ports/provider.py`) and raise the `DeliveryError` hierarchy (`ports/provider.py:86-182`).
- Credentials resolved via `CredentialResolver`/`SyntheticCredentialResolver`/`CredentialUnavailableError` (`providers/credentials.py`).
- Config models in `providers/config.py` use pydantic (already locked; no new dependency).
- Stdlib only for network: `http.client`/`urllib.parse`, `smtplib`, `ssl`, `asyncio`, `socket`, `html`, `json`, `logging`, `base64`, `ipaddress`.
- Trishul and ROLEX preserved unchanged; no code copied from external legacy implementations.
