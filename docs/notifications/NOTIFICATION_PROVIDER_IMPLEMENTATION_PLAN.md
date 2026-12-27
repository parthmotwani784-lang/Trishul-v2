# Notification Delivery — Implementation Plan

**Workstream:** Notification Delivery (stages A1–A6)
**Branch:** feature/notification-delivery
**Baseline:** eb60f49 (origin/main reviewed consolidated baseline)
**Date:** 2026-12-26
**Status:** Complete — all stages implemented, verified, and staged for local checkpoint commits

## Authorized scope

Implement three missing external delivery providers (Telegram Bot API, SMTP email, generic HTTPS webhook) on the verified consolidated baseline, reusing the existing Notification System without creating another manager, database, retry scheduler, event bus, or reporting engine. External providers are disabled by default and explicitly configured/enabled.

## Stages

### A1 — Confirm existing capability and reuse inventory

Confirm the existing Notification System contracts, ports, NotificationManager, and credential resolver. Document inventory (NOTIFICATION_CAPABILITY_AUDIT.md) and reuse matrix (NOTIFICATION_REUSE_MATRIX.md). No source changes beyond documentation.

### A2 — Telegram provider

Implement `TelegramProvider` (`src/trishul/notification_system/providers/telegram.py`):

- Telegram Bot API `sendMessage` over HTTPS with `ssl.create_default_context()` (certificate verification always on)
- Configurable bot credential reference (resolved via `CredentialResolver`, held in memory only, never logged)
- Configurable default chat ID; additional destinations from routing recipients
- Plain-text notification delivery with HTML escaping (`html.escape(text, quote=False)`) for HTML parse mode
- Bounded message size (max 4096 chars, `PayloadTooLargeError`)
- Rate-limit handling: HTTP 429 → `ProviderUnavailableError` (retryable, `retry_after` recorded)
- Accurate API response validation: 401/403 → `ProviderConfigurationError`; 400 → `RecipientNotFoundError`; 5xx → `ProviderUnavailableError`; other 4xx → `DeliveryError` retryable=False
- Connect timeout before dispatch = proven non-delivery (retryable `ProviderUnavailableError`); timeout after request sent = ambiguous unknown outcome (`RuntimeError`, no blind retry)
- `health_check` calls `getMe`; non-200 → unavailable; non-ok JSON → configuration error
- `attempt_id = "tg-{message_id or 'unknown'}-{attempt}"`; `chat_id` redacted in response_data
- Idempotency limitation documented: Telegram has no idempotency key for sendMessage; unknown outcomes are not retried

### A3 — SMTP email provider

Implement `SmtpEmailProvider` (`src/trishul/notification_system/providers/smtp_email.py`):

- Configurable SMTP host, port, TLS mode (TlsMode: PLAINTEXT/STARTTLS/SSL_TLS; no NONE)
- SSL_TLS uses `SMTP_SSL`; otherwise `SMTP` + `ehlo` + STARTTLS when advertised, else `ProviderConfigurationError` (no silent TLS downgrade)
- Authenticated SMTP via `credential_resolver.resolve` for username/password references; only `smtplib.SMTPAuthenticationError` caught → `ProviderConfigurationError`
- Sender configuration (sender_address, sender_name); `Message-ID` per notification
- Recipient-specific acceptance/rejection: 550/551/553 → `RecipientNotFoundError`; 530/535 → `ProviderConfigurationError`; other 5xx → `DeliveryError` retryable=False; 4xx → `ProviderUnavailableError` retryable
- Bounded message size (`max_message_chars`, `PayloadTooLargeError`)
- `validate_recipient`: "@" in address and <= 254 chars
- `_health_sync` connects/ehlo/starttls/login/quit; any exception → False
- Connect timeout before data = proven non-delivery (retryable); timeout after DATA sent = ambiguous unknown (`RuntimeError`, no blind retry)
- SMTP acceptance is not proof of final mailbox delivery
- `attempt_id = "smtp-{recipient_id}-{attempt}"`

### A4 — HTTPS webhook provider

Implement `WebhookProvider` (`src/trishul/notification_system/providers/webhook.py`):

- Configurable HTTPS endpoint; HTTP scheme rejected at construction
- SSRF protection: `_is_allowed_ip` blocks loopback/link-local/private/multicast/reserved/unspecified/metadata (169.254.169.254, fd00:ec2::254)
- Double DNS resolution at construction for rebinding detection; unstable resolution → `ProviderConfigurationError`
- No redirect following (3xx → `ProviderConfigurationError`, never forwards credentials)
- Bounded response read (`max_response_chars + 1`; oversized → `ProviderUnavailableError`)
- TLS always verified (`ssl.create_default_context()`)
- Auth mechanisms: NONE, BEARER_TOKEN, BASIC, CUSTOM_HEADER (no HMAC_SHA256); credential resolved once at construction
- Structured JSON payload; bounded request size (`max_request_chars`, `PayloadTooLargeError`)
- Response classification: 2xx success; 429 → `ProviderUnavailableError` retryable; 401/403/404 → `ProviderConfigurationError`; other 4xx → `DeliveryError` retryable=False; 5xx → `ProviderUnavailableError` retryable
- Connect timeout = proven non-delivery (retryable); timeout after headers sent = ambiguous unknown (`RuntimeError`, no blind retry)
- Response text stored as-is (not JSON-parsed)
- `attempt_id = "wh-{notification_id}-{attempt}"`; `validate_recipient` structure-only (non-empty <= 1024)

### A5 — Delivery recovery, routing and compatibility qualification

- Map every delivery outcome: confirmed acceptance, definitive rejection, proven non-delivery (retryable), temporary unavailability, rate limiting, unknown outcome (no blind retry), configuration/auth failure
- Reuse existing durable delivery identities, dispatch claims, retry policies, and recovery mechanisms; no duplicate dispatch from concurrent workers
- Document provider-specific reconciliation and idempotency limitations; do not claim exactly-once external delivery
- 72 behavioral tests (`tests/unit/notification_system/test_external_providers.py`) with synthetic transports and disposable fixtures; no real external delivery, no real credentials
- Confirm existing manager defaults unchanged; notification failure does not block the synthetic producer; existing notification lifecycle regression tests pass

### A6 — Final documentation and review ZIP

- Write delivery/recovery contract, configuration interface, qualification, and external test plan docs
- Update PROJECT_STATUS.md (repair one legacy encoding byte; append status entry) and HANDOFF.md (append section)
- Create checkpoint commits per stage A1–A6 (local only, no push/merge)
- Build TRISHUL_V2_Notification_Delivery_Review.zip with source, tests, docs, git diffs, qualification evidence, SHA-256 manifest; exclude credentials, databases, caches, venvs, unrelated artifacts
- Stop at offline implementation review gate

## Verification criteria

- `pytest tests/unit/notification_system/` → 179 passed
- `ruff check` → 0 issues
- `mypy --strict --python-version 3.14 src/trishul/notification_system/providers/` → no issues
- Python 3.14.10, venv `.venv\Scripts\python.exe`, PYTHONPATH=src, VIRTUAL_ENV unset for tooling

## Constraints (preserve verbatim)

No real external delivery; no real credentials (synthetic fixtures/references only); no new dependencies (stdlib only); no dependency installs; no push or merge; do not touch other worktrees (Codex Phase 7.7, Dashboard Management); preserve Trishul and ROLEX unchanged; offline mocks default; do not weaken tests or invent measurements; fail closed on unknown mandatory risk inputs; no live trades/platform connections/demo orders/destructive operations.
