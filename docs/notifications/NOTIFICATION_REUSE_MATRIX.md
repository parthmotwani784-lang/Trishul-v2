# Notification Delivery — Reuse Matrix

**Workstream:** Notification Delivery (A1)
**Branch:** feature/notification-delivery
**Baseline:** eb60f49 (origin/main reviewed consolidated baseline)
**Date:** 2026-12-26

## Reused components (existing, not modified)

| Component | Location | How it is reused |
|---|---|---|
| `DeliveryProviderPort` protocol | `src/trishul/notification_system/ports/provider.py:12` | All three providers implement this port (deliver, validate_recipient, health_check, get_delivery_metrics) |
| `DeliveryError` hierarchy | `src/trishul/notification_system/ports/provider.py:86-182` | Providers raise DeliveryError, ProviderUnavailableError, ProviderConfigurationError, RecipientNotFoundError, PayloadTooLargeError |
| `DeliveryAttempt`, `DeliveryProvider` enum | `src/trishul/notification_system/contracts/types.py` | Attempt records (tg-/smtp-/wh- attempt ids) and provider-type identity |
| `NotificationEnvelope` | `src/trishul/notification_system/contracts/notification.py` | Deliver input: payload, notification_id, correlation/causation ids |
| `RecipientConfig` | `src/trishul/notification_system/contracts/routing.py` | Recipient input; address non-empty validated at construction |
| `NotificationManager` | `src/trishul/notification_system/` | Dispatch, monitoring, durable claim recovery; defaults unchanged |
| `CredentialResolver` protocol | `src/trishul/notification_system/providers/credentials.py` | Providers resolve credential references at delivery time |
| `SyntheticCredentialResolver` | `src/trishul/notification_system/providers/credentials.py` | In-memory test-only resolver; tests inject it |
| `CredentialUnavailableError` | `src/trishul/notification_system/providers/credentials.py` | Raised for unknown references; converted to ProviderConfigurationError |

## Newly implemented (this workstream)

| Component | Location | Description |
|---|---|---|
| `config.py` | `src/trishul/notification_system/providers/config.py` | TlsMode, WebhookAuthMechanism, ProviderEnabled, TelegramProviderConfig, SmtpEmailProviderConfig, WebhookProviderConfig, NotificationProviderSettings |
| `telegram.py` | `src/trishul/notification_system/providers/telegram.py` | TelegramProvider: sendMessage over HTTPS, HTML escaping, rate-limit handling, chat_id redaction |
| `smtp_email.py` | `src/trishul/notification_system/providers/smtp_email.py` | SmtpEmailProvider: SSL_TLS/STARTTLS/PLAINTEXT, AUTH, recipient-level classification, bounded size |
| `webhook.py` | `src/trishul/notification_system/providers/webhook.py` | WebhookProvider: HTTPS-only, SSRF/rebinding protection, no redirect follow, bounded read, auth mechanisms |
| `__init__.py` | `src/trishul/notification_system/providers/__init__.py` | +10 lines: exports the three providers and credential-resolver symbols |
| `test_external_providers.py` | `tests/unit/notification_system/test_external_providers.py` | 72 behavioral tests (synthetic transports, no real delivery) |

## Nothing created

- No second NotificationManager
- No new notification database
- No new retry scheduler
- No new event bus
- No new reporting engine
- No new dashboard screens (configuration interfaces are typed, for future Dashboard Management integration)

## Dependency footprint

- Stdlib only: http.client/urllib.parse, smtplib, ssl, asyncio, socket, html, json, logging, base64, ipaddress, datetime, enum, typing
- Pydantic (already locked) for config models
- No new dependencies authorized or installed
