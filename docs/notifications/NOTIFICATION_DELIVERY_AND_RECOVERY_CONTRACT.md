# Notification Delivery — Delivery and Recovery Contract

## Current v2 contract — owner-selected terminable operations (2026-12-26)

This section supersedes the historical v1 text below. Authority:
[ND-ADR-001 v2](ND_ADR_001_v2_TERMINABLE_WORKER_DECISION.md). Runtime evidence:
[final matrix](NOTIFICATION_FINAL_QUALIFICATION_MATRIX.md). Real delivery and
production remain unauthorized; Linux runtime remains unqualified.

External delivery requires the existing SQLite outbox and exact current claim.
The dispatcher persists the recipient pending attempt and operation binding,
obtains owned containment and worker lifetime protection, then revalidates
ownership before PERMIT. No credential resolution, DNS, connection or request
may precede that permission. Every operation binds notification, recipient,
provider, durable attempt, outbox, claim token, random nonce and OS scope.
Public unmanaged external `deliver` refuses submission. Immediate, retry and
priority batch reuse the same claim path; in-memory fallback cannot submit an
external provider. Existing local provider defaults remain unchanged.

| Outcome | Evidence | Retry policy |
|---|---|---|
| Confirmed acceptance | Webhook final 2xx headers; SMTP accepted DATA; Telegram exact success with valid message/chat correlation | Terminal; never automatically resend |
| Proven rejection | Valid provider rejection evidence, permanent configuration/auth/recipient denial | Failed, nonretryable |
| Proven temporary non-delivery | Before-effect connection failure; valid rate-limit rejection; SMTP temporary rejection | Existing bounded durable retry, with original route and due-time checks |
| Unknown external effect | Lost ACK, generic HTTP/API 5xx, malformed/incomplete acknowledgement, deadline/cancellation after possible transmission | Unknown recipient, never automatically retried |
| Unconfirmed termination | Worker/startup quiescence cannot be proved | Retain durable ownership and admission slot; quarantine/degrade/block; no resubmission |

One monotonic operation budget includes startup, resolver, DNS, TLS, send, ACK
and cleanup. Deadline breach or cancellation initiates termination. Cancellation
of an await or future is never proof of worker exit. The parent waits on the
owned process and OS lifetime guards; no PID-only or lease-only recovery.
The nominal termination-confirmation wait is bounded, but actual OS termination
is not physically guaranteed. Failure to confirm retains quarantine.

Acceptance is recorded independently of cleanup and protected against later
pending/unknown snapshots. If an acceptance commit succeeds but its callback ACK
is lost, reconciliation reads the exact same durable worker record. No network
replay is used for that lookup. Unknown generic external effects have no supported
authoritative remote reconciliation adapter; they stay unknown until a separately
authorized review supplies original evidence.

SQLite lease expiry does not free a live worker. Both recorded lifetime guards
must be quiescent in their original scope before recovery. An original pending
attempt then becomes unknown; an original confirmed acceptance remains success.
Worker results and terminal accounting are fenced by exact operation/token.
Quarantine can classify the attempt as unknown (or retain already confirmed
acceptance) while still retaining execution ownership. These are distinct states.
Unknowns are exposed separately from failures. Child-local counters never update
parent metrics; only the parent's once-only fenced outcome decision does.

Credentials use the existing resolver port. Qualified offline transfer is a
bounded, scoped synthetic resolver snapshot over private inherited IPC. No secret
in argv, environment, persistent IPC, guard names, databases or diagnostics.
Operational resolver transfer, including DM-1 integration, fails closed until a
process-safe adapter is reviewed. No native store or independent DM-1 worktree was
changed. Output is bounded JSON with fixed codes and allowlisted typed evidence;
raw exception chains, response bodies and arbitrary retry text are excluded.

Canonical webhook authorization uses HTTPS, normalized ASCII hostname (case and
trailing dot), explicit/default port, and **exact path/query octets**. Empty path
means `/`; default port is 443. Different path/query order/encoding is not silently
equated. Userinfo, fragments, control characters, backslashes and invalid ports
are rejected. All DNS answers must be safe globally routable unicast addresses;
mapped IPv6 is normalized for policy. The validated IP is pinned while original
hostname/SNI/certificate verification and Host identity are retained. No redirects.

P0 is highest priority, P4 lowest. Provider and recipient filters apply before
delivery credentials. P0 continues to bypass existing suppression/rate controls;
it does not bypass destination authorization or create new Guardian/risk policy.
Telegram/SMTP destinations come from trusted routing recipients and retain
legitimate multiple-recipient operation. SMTP's additional configured recipients
do not remove the trusted routing boundary or grant an arbitrary caller authority.

Health probes use bounded isolated execution with finite admission. Webhook health
opens TCP/TLS only, Telegram uses GET getMe, and SMTP performs setup/AUTH only.
No routine test notification/POST/MAIL/DATA side effect. Shutdown stops admission
and confirms exit or retains quarantine before persistence is closed.

No exactly-once external delivery, final mailbox/read confirmation, mixed-version
active-store migration, physical durability, host SLO or production readiness is
established. Only fresh/disposable updated SQLite consumers were qualified. Old
writers and legacy active external attempts must not be mixed with this protocol.

## Historical v1 contract (preserved; superseded above)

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
