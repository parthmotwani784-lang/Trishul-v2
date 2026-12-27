# Notification Delivery — Configuration Interface

**Workstream:** Notification Delivery (A6)
**Branch:** feature/notification-delivery
**Baseline:** eb60f49 (origin/main reviewed consolidated baseline)
**Date:** 2026-12-26

## Purpose

Typed configuration contracts for the three external delivery providers, intended for future Dashboard Management integration (save/enable/disable routing, view health and last delivery status, request an explicitly authorized test notification). Contains credential **references**, not plaintext secrets. Secrets are resolved at delivery time through a `CredentialResolver` and held in memory only.

## Design principles

- All fields optional with safe disabled-by-default defaults (`enabled=False`); existing `NotificationManager` behaviour is unchanged — external providers are only active when explicitly constructed, configured, and enabled.
- Credential references, not plaintext secrets; never serialized into logs/errors/metrics/status projections; secret values are redacted (`_redact` shows only last 4 chars).
- `NotificationProviderSettings.enabled_providers()` returns provider type names whose config is enabled and usable.

## Config models

Location: `src/trishul/notification_system/providers/config.py`

### Common base — `ProviderEnabled`

| Field | Type | Default | Meaning |
|---|---|---|---|
| `enabled` | bool | `False` | Provider disabled by default; must be explicitly enabled |
| `categories` | list[str] | `[]` | Notification categories handled; empty = all |
| `min_severity` | Literal["P0","P1","P2","P3","P4"] | "P3" | Minimum priority this provider delivers |

### Enums

- `TlsMode`: `PLAINTEXT`, `STARTTLS`, `SSL_TLS` (no `NONE`; PLAINTEXT insecure, discouraged, logged as warning)
- `WebhookAuthMechanism`: `NONE`, `BEARER_TOKEN`, `BASIC`, `CUSTOM_HEADER` (no `HMAC_SHA256`)

### `TelegramProviderConfig` (extends ProviderEnabled)

| Field | Type | Default | Meaning |
|---|---|---|---|
| `bot_token_reference` | str | `""` | Credential reference for Telegram bot token (not the token) |
| `chat_id` | str | `""` | Default chat ID destination; additional destinations from routing |
| `parse_mode` | Literal["HTML","MarkdownV2","None"] | "HTML" | Message formatting mode; HTML + escaping is safe default |
| `max_message_chars` | int (1–4096) | 4096 | Max outgoing message length (Telegram limit 4096 code points) |

### `SmtpEmailProviderConfig` (extends ProviderEnabled)

| Field | Type | Default | Meaning |
|---|---|---|---|
| `host` | str | `""` | SMTP server host |
| `port` | int (1–65535) | 587 | SMTP server port |
| `tls_mode` | TlsMode | `STARTTLS` | TLS mode; STARTTLS or SSL_TLS required for verified transport |
| `sender_address` | str | `""` | Envelope From / From header address |
| `sender_name` | str | "TRISHUL" | Friendly sender name |
| `username_reference` | str | `""` | Credential reference for SMTP AUTH username (optional) |
| `password_reference` | str | `""` | Credential reference for SMTP AUTH password (optional) |
| `recipients` | list[str] | `[]` | Authorized recipient mail addresses (in addition to routing) |
| `max_message_chars` | int (>=1) | 1024*1024 | Max total message size (headers + body) in bytes |

### `WebhookProviderConfig` (extends ProviderEnabled)

| Field | Type | Default | Meaning |
|---|---|---|---|
| `endpoint` | str | `""` | HTTPS webhook destination URL (HTTP and unsafe hosts rejected) |
| `auth_mechanism` | WebhookAuthMechanism | `NONE` | Auth mechanism applied to the configured endpoint only |
| `auth_credential_reference` | str | `""` | Credential reference for webhook authorization (optional) |
| `auth_header_name` | str | "Authorization" | Header name for CUSTOM_HEADER mechanism |
| `max_request_chars` | int (>=1) | 64*1024 | Max serialized request body size in bytes |
| `max_response_chars` | int (>=1) | 64*1024 | Max response body read size in bytes |
| `connect_timeout_seconds` | float (0–60) | 10.0 | Connection establishment timeout in seconds |
| `read_timeout_seconds` | float (0–120) | 20.0 | Response read timeout in seconds |

### `NotificationProviderSettings` (aggregate)

| Field | Type | Default | Meaning |
|---|---|---|---|
| `telegram` | TelegramProviderConfig | `default_factory` | Telegram provider settings |
| `email` | SmtpEmailProviderConfig | `default_factory` | SMTP email provider settings |
| `webhook` | WebhookProviderConfig | `default_factory` | Webhook provider settings |

`enabled_providers() -> list[str]`: returns `["telegram"]`/`["email"]`/`["webhook"]` for configs that are enabled and have required fields (telegram: token reference + chat_id; email: host + sender_address; webhook: endpoint).

## Dashboard integration requirements (future, not implemented)

Typed interfaces only — no dashboard screens, no Dashboard Management worktree changes:

- Save provider configuration (via `NotificationProviderSettings` / per-provider configs)
- Enable or disable provider (`enabled` flag)
- Configure routing preferences (`categories`, `min_severity`)
- View provider health (`health_check()` → bool)
- View last delivery status (`get_delivery_metrics()` + `_last_error`, redacted)
- Request an explicitly authorized test notification (through `NotificationManager.dispatch`, provider gated on `enabled`)

## Secret handling

- No secret values exposed through configuration reads, logs, errors, metrics, reports, or status projections.
- `_redact(value)` returns `""` for empty, otherwise `*`×(len-4) + last 4 chars.
- `CredentialResolver.resolve(reference) -> secret`; `SyntheticCredentialResolver` is in-memory, test-only, never persisted; `CredentialUnavailableError` raised for unknown refs → converted to `ProviderConfigurationError` at provider construction.

## Provider construction (not config keywords)

Providers take a `CredentialResolver` plus either individual fields (Telegram) or a config object (SMTP: `SmtpEmailProviderConfig`; Webhook: `WebhookProviderConfig`). Webhook destination safety (SSRF, scheme, hostname) is enforced at construction, so an unsafe endpoint can never be used for delivery.
