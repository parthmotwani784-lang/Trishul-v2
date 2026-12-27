# Notification Delivery — Capability Audit

**Workstream:** Notification Delivery (A1)
**Branch:** feature/notification-delivery
**Baseline:** eb60f49 (origin/main reviewed consolidated baseline)
**Date:** 2026-12-26
**Status:** Complete — A1 confirmed, reused inventory documented

## Scope

Audit the existing TRISHUL V2 Notification System to confirm what delivery capability already exists, what is missing, and which components are safe to reuse for the three external delivery providers (Telegram Bot API, SMTP email, generic HTTPS webhook). This is a read-only inventory; no source was modified during the audit itself.

## Existing capability (reused unchanged)

The consolidated baseline already contains a complete local Notification System:

| Component | Location | Role |
|---|---|---|
| `DeliveryProviderPort` protocol | `src/trishul/notification_system/ports/provider.py:12` | Provider interface: deliver, validate_recipient, health_check, get_delivery_metrics |
| `DeliveryError` hierarchy | `src/trishul/notification_system/ports/provider.py:86` | DeliveryError, ProviderUnavailableError, ProviderConfigurationError, RecipientNotFoundError, PayloadTooLargeError |
| `DeliveryAttempt` / `DeliveryProvider` types | `src/trishul/notification_system/contracts/types.py` | Attempt record, provider enum (TELEGRAM, EMAIL, WEBHOOK) |
| `NotificationEnvelope` | `src/trishul/notification_system/contracts/notification.py` | Intake envelope with payload, notification_id, correlation/causation ids |
| `RecipientConfig` | `src/trishul/notification_system/contracts/routing.py` | Routing recipient (address, recipient_id, categories, priority); model_validator rejects empty address |
| `NotificationManager` | `src/trishul/notification_system/` | Intake, dispatch, monitoring, reporting; durable claim-recovery outbox |
| `CredentialResolver` protocol / `SyntheticCredentialResolver` / `CredentialUnavailableError` | `src/trishul/notification_system/providers/credentials.py` | In-memory test-only credential resolution, never persisted |
| In-memory provider | `src/trishul/notification_system/providers/in_memory.py` | Local durable delivery reference |
| Local durable provider | `src/trishul/notification_system/providers/local_durable.py` | SQLite-backed durable delivery |
| Control-plane provider | `src/trishul/notification_system/providers/control_plane.py` | Control-plane delivery |
| Failure-injection provider | `src/trishul/notification_system/providers/failure_injection.py` | Test fault injection |

## Confirmed gaps

None of the following external delivery adapters existed on the baseline:

- `TelegramProvider` — Telegram Bot API `sendMessage` over HTTPS
- `SmtpEmailProvider` — authenticated SMTP with verified TLS (STARTTLS/SSL_TLS)
- `WebhookProvider` — generic HTTPS webhook with SSRF hardening
- Provider config models (TlsMode, WebhookAuthMechanism, per-provider configs, NotificationProviderSettings)
- External-provider exports in `providers/__init__.py`

No new NotificationManager, notification database, retry scheduler, event bus, or reporting engine was created or is needed; the existing ones are reused.

## Constraints observed

- No real external delivery: no real Telegram messages, emails, or webhook requests. Tests inject synthetic/disposable transports.
- No real credentials: credential references only; `SyntheticCredentialResolver` is in-memory and test-only, never persisted.
- No new dependencies: stdlib only (http.client/urllib, smtplib, ssl, asyncio, socket).
- Offline mocks are the default; no broker connectivity, no live trades, no platform connections.
- Existing `NotificationManager` defaults must remain unchanged; external providers are disabled by default and explicitly configured/enabled.
- No push or merge; stop at the offline implementation review gate.

## Source provenance

All reused components originate from the baseline `eb60f49` (origin/main). New providers are built against `DeliveryProviderPort` and the `DeliveryError` hierarchy in `ports/provider.py`, resolving credentials through `providers/credentials.py`. No code was copied from external Trishul/ROLEX legacy implementations; Trishul and ROLEX are preserved unchanged.
