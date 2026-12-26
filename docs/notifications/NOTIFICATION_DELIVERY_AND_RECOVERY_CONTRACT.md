# Notification Delivery — Delivery and Recovery Contract

**Workstream:** Notification Delivery (A5)
**Branch:** feature/notification-delivery
**Baseline:** eb60f49 (origin/main reviewed consolidated baseline)
**Date:** 2026-12-26

## Purpose

Define the delivery semantics, error classification, retry policy, and recovery behavior for the three external delivery providers (Telegram, SMTP email, HTTPS webhook). Reuses the existing `DeliveryError` hierarchy and `NotificationManager` durable claim-recovery outbox; creates no new retry scheduler or event bus.

## Delivery outcome taxonomy

Every `deliver(envelope, recipient, attempt, timeout_seconds)` call resolves to exactly one of these outcomes:

| Outcome | Meaning | Retryable? | Provider action |
|---|---|---|---|
| Confirmed acceptance | Provider returned 2xx / success | N/A (terminal success) | Record `DeliveryAttempt` status=success |
| Definitive rejection | Provider permanently rejected (bad creds, bad recipient, bad request) | No | Raise `DeliveryError`/`ProviderConfigurationError`/`RecipientNotFoundError` (retryable=False) |
| Proven non-delivery | Connect timeout before request sent | Yes (retryable) | Raise `ProviderUnavailableError` |
| Temporary provider unavailability | 429 rate limit, 5xx server error, SMTP 4xx | Yes (retryable) | Raise `ProviderUnavailableError` |
| Rate limiting | HTTP 429 / SMTP transient | Yes (retryable) | Raise `ProviderUnavailableError`; `retry_after` recorded where available |
| Unknown delivery outcome | Timeout after request possibly reached provider | **No** (no blind retry) | Raise `RuntimeError` (not a `DeliveryError`) |
| Configuration/auth failure | Missing creds, bad TLS, unsafe endpoint, redirect | No | Raise `ProviderConfigurationError` (retryable=False) |

## Timeout semantics

- **Connect timeout** (before the request is sent): proven non-delivery → retryable `ProviderUnavailableError`. Safe to retry.
- **Timeout after headers/request sent**: ambiguous — the request may have been accepted before the acknowledgement was lost → re-raised as `RuntimeError`, **not** retried blindly. Callers must reconcile against the original delivery intent rather than resend.

This applies identically to Telegram (`http.client.HTTPSConnection`), SMTP (`smtplib` around DATA), and Webhook (`http.client.HTTPSConnection`).

## Error classification by provider

### Telegram (TelegramProvider)

- 429 → `ProviderUnavailableError` (retryable); `retry_after` from response parameters recorded in `_last_error`
- 401/403 → `ProviderConfigurationError` (retryable=False)
- 400 → `RecipientNotFoundError` (retryable=False)
- 5xx → `ProviderUnavailableError` (retryable)
- other 4xx → `DeliveryError` (retryable=False)
- Connect `TimeoutError` → `ProviderUnavailableError` (retryable)
- Post-headers `TimeoutError` → re-raised → `RuntimeError` unknown (no retry)
- `getMe` health: non-200 → unavailable; non-ok JSON → configuration error; parse error → False
- `attempt_id = "tg-{message_id or 'unknown'}-{attempt}"`; `chat_id` redacted in `response_data`

### SMTP email (SmtpEmailProvider)

- SSL_TLS → `SMTP_SSL`; STARTTLS required if advertised, else `ProviderConfigurationError` (no silent downgrade); PLAINTEXT allowed only via explicit config with a warning
- `SMTPAuthenticationError` → `ProviderConfigurationError`
- 550/551/553 → `RecipientNotFoundError`; 530/535 → `ProviderConfigurationError`; other 5xx → `DeliveryError` (retryable=False); 4xx → `ProviderUnavailableError` (retryable)
- Timeout before DATA → `ProviderUnavailableError` (retryable); timeout after DATA sent → `RuntimeError` unknown
- `validate_recipient`: "@" in address and <= 254 chars
- `attempt_id = "smtp-{recipient_id}-{attempt}"`
- SMTP acceptance is not proof of final mailbox delivery

### HTTPS webhook (WebhookProvider)

- Endpoint validated at construction: HTTPS only, hostname required, double DNS resolution, SSRF block (loopback/link-local/private/multicast/reserved/unspecified/metadata incl. 169.254.169.254), unstable resolution → `ProviderConfigurationError`
- 3xx → `ProviderConfigurationError` (redirects never followed; credentials never forwarded off-host)
- Bounded read (`max_response_chars + 1`; oversized → `ProviderUnavailableError`)
- 2xx → success; 429 → `ProviderUnavailableError` (retryable, `Retry-After` recorded); 401/403/404 → `ProviderConfigurationError`; other 4xx → `DeliveryError` (retryable=False); 5xx → `ProviderUnavailableError` (retryable)
- Connect timeout → `ProviderUnavailableError` (retryable); timeout after headers sent → `RuntimeError` unknown
- Response text stored as-is; not JSON-parsed
- `attempt_id = "wh-{notification_id}-{attempt}"`; `validate_recipient` structure-only (non-empty <= 1024)

## Idempotency and exactly-once

- **No exactly-once external delivery is claimed.** The Telegram Bot API has no idempotency key for `sendMessage`; SMTP and webhook destinations likewise provide no idempotency guarantee in this implementation.
- Unknown outcomes are reported as `unknown` (RuntimeError) and **not** blindly retried, because a retry after an ambiguous outcome may duplicate delivery.
- Durable delivery intent is recorded before external dispatch via the existing `NotificationManager` outbox/claim mechanism; results are persisted per recipient; only due failures are retried within configured bounds; unknown effects are dead-lettered.
- Stable operation identity across restart: attempt ids incorporate notification_id and attempt number; recipient identity is stable.
- No duplicate dispatch from concurrent workers is guaranteed by the existing claim-recovery mechanism, not re-implemented here.

## Recovery

- Durable delivery intent before external dispatch (existing `NotificationManager` outbox).
- Stable operation identity across restart (attempt_id scheme).
- Provider acceptance followed by persistence failure: the attempt is recorded against the original notification id; recovery replays from committed evidence; unknown effects resolve by lookup of the original effect (existing lifecycle).
- Bounded retry attempts and delays: retries only due failures within configured bounds; unknown effects dead-lettered.
- Truthful delivery status: `DeliveryAttempt.status` is one of pending/success/failed/timeout; unknown outcomes surface as exceptions, not fabricated successes.

## Provider-specific reconciliation limitations

| Provider | Limitation |
|---|---|
| Telegram | No idempotency key; acceptance = queued by Telegram, not read by recipient; unknown outcomes not retried |
| SMTP | Server acceptance is not proof of final mailbox delivery; per-recipient rejection is transactional |
| Webhook | No response parsing; acceptance = HTTP 2xx at the endpoint only; no end-to-end delivery confirmation |

## What is not changed

- `NotificationManager` defaults unchanged
- No new retry scheduler, event bus, database, or reporting engine
- External providers explicitly configured and enabled (disabled by default)
- No real external delivery; no real credentials (synthetic fixtures/references only)
