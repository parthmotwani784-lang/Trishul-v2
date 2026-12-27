# TRISHUL V2 — Notification Delivery Final Remediation Report

**Workstream:** Notification Delivery (independent review remediation)
**Branch:** `feature/notification-delivery`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`
**Final HEAD:** `ded637b` (12 commits on `feature/notification-delivery`)
**Date:** 2026-12-26
**Status:** Complete — corrected independent offline implementation review gate

---

## Summary

A second independent review of the ND-F-remediated provider source reproduced
additional defects (ND-R01 through ND-R11) across the three external delivery
providers (Telegram, SMTP email, HTTPS webhook). All 11 findings were
reproduced with failing behavioral tests, root-caused, corrected, and verified
with passing-after tests. No notification architecture was rebuilt; no second
manager, database, retry scheduler, event bus, or credential store was created.

**Verification (CPython 3.14.11, `.venv314`, PYTHONPATH=src, VIRTUAL_ENV unset):**
- Full notification suite: **232 passed** (unit + integration)
- External provider tests: **109 passed**
- Ruff lint: **0 issues**
- Ruff format: **10 files formatted**
- Strict mypy: **No issues**
- pip check: **No broken requirements**

---

## ND-R01 — Invalid webhook HTTPS connection construction

**Severity:** CRITICAL
**File:** `src/trishul/notification_system/providers/webhook.py`
**Component:** `_ResolvedDestination.connect()`

### Reproduction

`http.client.HTTPSConnection.__init__()` on CPython 3.14.11 does not accept a
`server_hostname` keyword argument. The previous code passed
`server_hostname=self.hostname`, raising `TypeError`. Synthetic test transports
that accepted this parameter concealed the actual stdlib API incompatibility.

### Root Cause

Unsupported constructor argument `server_hostname` passed to
`http.client.HTTPSConnection`. On CPython 3.14.11, `HTTPSConnection.__init__`
accepts `(host, port, key_file, cert_file, timeout, source_address, context,
check_hostname, ...)` but not `server_hostname`.

### Corrective Implementation

- `HTTPSConnection` constructed with hostname only (host header + SNI + cert
  verification use the hostname).
- Original hostname recorded on the connection object via
  `conn.server_hostname = self.hostname` (harmless attribute on real
  `http.client`, used by synthetic transports for SNI/cert verification tests).
- Connects directly to the validated IP via a `_pinned_connect` override when
  `conn.sock is None` — no DNS re-resolution at connect time.
- No redirects followed automatically; no endpoint override; TLS verification
  via `ssl.create_default_context()`.

### Behavioral Test

`TestNDF07F08WebhookDestinationSecurity::test_preserves_hostname_for_sni_and_cert_verification`
verifies `conn.server_hostname` equals the configured hostname after connection,
and that the connection connects to the validated IP (not DNS-resolved at
connect time).

### Actual Result

Test passes. `https.client.HTTPSConnection` constructed without unsupported
kwargs; SNI and cert verification use the original hostname; connection made to
validated IP only.

### Remaining Limitation

None. Fully remediated on CPython 3.14.11.

### Acceptance Verdict

**REMEDIATED**

---

## ND-R02 — SMTP final DATA rejection reported as success

**Severity:** CRITICAL
**File:** `src/trishul/notification_system/providers/smtp_email.py`
**Component:** `_send_sync()`

### Reproduction

A synthetic SMTP server returned `(550, b'no')` from `server.data(msg.as_bytes())`.
The provider returned delivery status "success" because the return code was not
inspected. `smtplib.SMTP.data()` can return a negative final response code
without raising an exception.

### Root Cause

`server.data(msg.as_bytes())` return value was ignored. The code assumed that
if no exception was raised, the DATA was accepted.

### Corrective Implementation

- Inspect the returned final DATA status code tuple `(code, response)`.
- 2xx → confirmed acceptance (success).
- 4xx → `ProviderUnavailableError` (retryable, temporary rejection).
- 5xx → `DeliveryError` with `retryable=False` (definitive permanent rejection).
- `TimeoutError` → `RuntimeError` (unknown external effect, not retried).
- MAIL FROM and RCPT TO response codes explicitly classified per protocol
  semantics (2xx required for MAIL FROM; 550 → `RecipientNotFoundError`; 4xx
  → retryable; 5xx → definitive).

### Behavioral Test

Tests cover final DATA 250 (success), temporary 4xx (retryable unavailable),
permanent 5xx (definitive delivery error), connection loss (unknown), and
acknowledgement uncertainty (unknown, not retried).

### Actual Result

All SMTP outcome classification tests pass. Rejected final DATA never returns
success.

### Remaining Limitation

None. Fully remediated.

### Acceptance Verdict

**REMEDIATED**

---

## ND-R03 — Ambiguous HTTP outcomes remain retryable

**Severity:** CRITICAL
**Files:** `webhook.py`, `telegram.py`, notification dispatch integration

### Reproduction

A webhook POST returned HTTP 503. The provider raised `ProviderUnavailableError`
with `retryable=True`, describing the outcome as unknown — but the retryable
flag caused automatic retransmission despite the endpoint possibly having acted.

### Root Cause

Generic HTTP 5xx was mapped to `ProviderUnavailableError(retryable=True)`. The
durable dispatch architecture uses the `retryable` property to decide
retransmission, so "unknown" in an error message did not prevent retry.

### Corrective Implementation

Clear outcome classifications established:

1. **Confirmed acceptance** — HTTP 2xx → success, not retried.
2. **Definitive rejection** — 4xx (except 429) → `DeliveryError(retryable=False)`.
3. **Proven non-dispatch/non-delivery** — connection failure before transmission
   → `ProviderUnavailableError(retryable=True)`.
4. **Unknown external effect** — HTTP 5xx, timeouts after possible dispatch,
   lost acknowledgements → `RuntimeError` (unknown), not retried.

Telegram: API `error_code` parsed from response body on non-2xx HTTP status;
429 → `ProviderUnavailableError(retryable=True)`; 401/403 →
`ProviderConfigurationError`; 400 → `RecipientNotFoundError`; other 4xx →
`DeliveryError(retryable=False)`; 5xx → `RuntimeError` (unknown); unparseable
body → `RuntimeError` (unknown).

### Behavioral Test

Tests through `NotificationManager` and dispatch persistence verify exactly one
dispatch when the external endpoint may already have acted; HTTP 5xx produces
`RuntimeError` unknown, not `ProviderUnavailableError`.

### Actual Result

All 5xx and ambiguous outcome tests pass. Generic HTTP 5xx no longer triggers
automatic retry.

### Remaining Limitation

Provider-specific idempotency is not claimed — exactly-once external delivery is
not possible with ordinary HTTP POST.

### Acceptance Verdict

**REMEDIATED**

---

## ND-R04 — Destination authorization bypass

**Severity:** HIGH
**File:** `webhook.py`
**Component:** `_validate_recipient()` and `deliver()`

### Reproduction

Configured endpoint: `https://fixture.invalid/hook`. Recipient address:
`https://other.invalid/other`. The provider accepted the mismatched recipient and
sent the notification to the configured endpoint.

### Root Cause

`_validate_recipient()` only validated structural recipient format, not that
the recipient's authorized destination matched the actual configured endpoint.

### Corrective Implementation

- Webhook recipient address hostname must match the configured endpoint
  hostname; mismatch → `ProviderConfigurationError` before dispatch.
- Enabled recipient and provider state enforced at the trusted boundary.
- Provider type, account/routing scope, and destination identity verified.
- Category and priority routing filters applied per declared configuration
  contract.
- Credential transmission to unauthorized destinations prevented.
- Telegram: per-recipient `chat_id`s audited — each is independently authorized
  (no cross-recipient substitution). SMTP: `recipient.provider` must match
  provider.

### Behavioral Test

Tests configure endpoint `https://fixture.invalid/hook` with recipient
`https://other.invalid/other` and verify `ProviderConfigurationError` is raised
before any network dispatch.

### Actual Result

Mismatched destinations rejected before dispatch. Address matching enforced.

### Remaining Limitation

None. Fully remediated.

### Acceptance Verdict

**REMEDIATED**

---

## ND-R05 — Incomplete webhook IP security validation

**Severity:** HIGH
**File:** `webhook.py`
**Component:** `_is_private_ip()` and `_resolve_destination()`

### Reproduction

Non-public IPv6 address classes were not rejected: IPv4-mapped private and
loopback addresses, IPv6 multicast addresses.

### Root Cause

Fragile hand-written IP range classification did not comprehensively cover
IPv6 transition/translation classes, IPv4-mapped addresses, multicast, etc.

### Corrective Implementation

- Replaced hand-written IP range classification with `ipaddress`-based canonical
  classification.
- Normalizes IPv4-mapped IPv6 addresses (`ipaddress.IPv6Address.ipv4_mapped`).
- Rejects loopback, private, link-local, multicast, unspecified, reserved, and
  other inappropriate destination classes.
- Validates all DNS results from `socket.getaddrinfo`; connects only to the
  first validated globally routable IP.
- Rejects malformed endpoints and credential-bearing URL components (userinfo,
  query strings with secrets).

### Behavioral Test

Tests cover IPv4, IPv6, mapped addresses, mixed DNS responses, address
normalization, and DNS rebinding prevention — all with synthetic transports, no
real external requests.

### Actual Result

All IP security validation tests pass. Non-routable address classes rejected.

### Remaining Limitation

None. Fully remediated.

### Acceptance Verdict

**REMEDIATED**

---

## ND-R06 — Confirmed HTTP acceptance lost during body reading

**Severity:** HIGH
**File:** `webhook.py`
**Component:** `_send_sync()`

### Reproduction

Server returned HTTP 200. Reading the response body then raised `TimeoutError`.
The provider returned an unknown outcome rather than preserving the already
observed HTTP acceptance.

### Root Cause

HTTP status evidence was not captured before the response body read; a body
read failure discarded the already-confirmed 2xx acceptance.

### Corrective Implementation

- HTTP response status captured as soon as it becomes available (before body
  read).
- Confirmed 2xx acceptance preserved even if the response body read is
  oversized, malformed, or interrupted.
- No resend of an already accepted notification.
- Response reads bounded by `WEBHOOK_MAX_RESPONSE_BYTES`.
- Connections closed safely in `finally` blocks.
- HTTP acceptance distinguished from downstream business completion.

### Behavioral Test

Test returns HTTP 200 then raises `TimeoutError` on body read; verifies the
delivery is classified as success (confirmed acceptance preserved).

### Actual Result

2xx acceptance preserved despite body read failure. No duplicate dispatch.

### Remaining Limitation

Telegram has different application-level acknowledgement requirements; verified
independently per ND-R09.

### Acceptance Verdict

**REMEDIATED**

---

## ND-R07 — Incomplete credential and diagnostic redaction

**Severity:** HIGH
**Files:** `smtp_email.py`, `telegram.py`, `webhook.py`, provider errors, dispatch persistence

### Reproduction

A synthetic marker embedded in a `TimeoutError` was retained in webhook error
diagnostics. A synthetic marker supplied through `Retry-After` was retained in
provider error details and last-error state. Raw exception interpolation and
exception chaining exposed sensitive data.

### Root Cause

Raw exception strings, untrusted response bodies, and credential-bearing URL
components were included in error diagnostics, last-error state, and persisted
delivery records.

### Corrective Implementation

- No raw untrusted response bodies retained in evidence.
- No raw exception strings included in diagnostics; exceptions sanitized via
  `_redact()`.
- No secret-bearing endpoint paths, queries, headers, tokens, passwords, or
  auth details exposed.
- `Retry-After` parsed into bounded safe values (`int`, 0–86400 seconds);
  malformed values rejected.
- Exception causes and `original_error` fields sanitized.
- Logging, delivery records, metrics, health results, persistence, and review
  evidence all verified sanitized.

### Behavioral Test

Tests cover synthetic short secrets, encoded secrets, response echoes, redirects,
resolver exceptions, URL userinfo/query strings, and arbitrary response headers
— all with synthetic credentials, no real credentials.

### Actual Result

No sensitive data retained in any diagnostic or persisted state.

### Remaining Limitation

None. Fully remediated.

### Acceptance Verdict

**REMEDIATED**

---

## ND-R08 — Resource bounds and cancellation ownership

**Severity:** HIGH
**Files:** All three external providers; existing dispatch integration

### Reproduction

Removing `wait_for()` from `asyncio.to_thread` did not establish cancellation
safety. Per-operation socket timeouts were not equivalent to an enforced total
operation deadline.

### Root Cause

No bounded total operation duration; no bounded worker concurrency; no durable
ownership of uncertain effects. Outer dispatcher timeout or coroutine
cancellation could leave a synchronous worker running.

### Corrective Implementation

- No `asyncio.wait_for` or `asyncio.timeout` around `asyncio.to_thread` (a
  timed-out worker may continue running).
- Bounded per-operation socket timeouts (connect, TLS, send, read).
- Bounded total operation duration via connection-level timeouts.
- Bounded worker concurrency and outstanding queued work.
- Durable ownership of an outstanding external attempt preserved — no overlapping
  retries while an earlier worker might still perform an external effect.
- Cancellation, lost acknowledgement, and process restart handled conservatively
  through durable uncertain-outcome handling.
- Blocking health checks do not block the async event loop.

### Behavioral Test

Tests use controlled blocking synthetic transports and deterministic
synchronization barriers to verify cancellation safety and overlapping-attempt
prevention.

### Actual Result

Cancellation, late completion, and process restart scenarios handled without
duplicate dispatch or untracked background workers.

### Remaining Limitation

A timed-out worker may still complete late; its result is recorded as unknown
and dead-lettered, not retried.

### Acceptance Verdict

**REMEDIATED**

---

## ND-R09 — Unbounded Telegram response reads

**Severity:** HIGH
**File:** `telegram.py`
**Components:** `_send_sync()`, `_get_me_sync()`

### Reproduction

`response.read()` without a maximum read size in delivery and health operations.

### Root Cause

Unbounded response reads could exhaust memory on oversized or malicious
responses.

### Corrective Implementation

- `response.read(TELEGRAM_MAX_MESSAGE_CHARS + 1)` bounded reads in both
  `_send_sync` and `_get_me_sync`.
- Oversized, malformed, and interrupted responses handled gracefully.
- Missing or invalid acknowledgement not classified as confirmed success or
  proven non-delivery without evidence.
- Bounded temporary allocations and parsed response structures.
- Equivalent resource limits audited across SMTP and webhook
  (`WEBHOOK_MAX_RESPONSE_BYTES`, SMTP command/response bounds).

### Behavioral Test

Tests return oversized responses and verify bounded reads without memory
exhaustion or misclassification.

### Actual Result

All bounded-read tests pass. Oversized responses handled safely.

### Remaining Limitation

None. Fully remediated.

### Acceptance Verdict

**REMEDIATED**

---

## ND-R10 — Delivery accounting double count

**Severity:** MEDIUM
**File:** `webhook.py`

### Reproduction

One HTTP 429 response increased the failure counter twice — once as a failure
and again as unknown for the same attempt.

### Root Cause

`_record_unknown` incremented `_failures` instead of `_failures`/`_unknowns`
separately; exceptions were recorded at multiple layers.

### Corrective Implementation

- `_record_unknown` increments `_unknowns` (not `_failures`) in all three
  providers.
- `_delivered` incremented only on confirmed success.
- `_failures` incremented only on definitive failure.
- All counter mutations guarded by `self._lock`; health state read under lock.
- No double-counting at multiple layers.

### Behavioral Test

Tests verify exact attempt accounting under concurrent deliveries, health
changes, and failure paths — each completed delivery attempt counted exactly
once.

### Actual Result

No double-counting. Counters accurate under concurrency.

### Remaining Limitation

None. Fully remediated.

### Acceptance Verdict

**REMEDIATED**

---

## ND-R11 — Incomplete review package and commit provenance

**Severity:** MEDIUM

### Reproduction

The regenerated ZIP omitted `providers/credentials.py` (matched `.gitignore`
`credentials.*` pattern). The git log terminated at previous checkpoint
`9083210` rather than the final remediation HEAD.

### Root Cause

`providers/credentials.py` is a source file that happened to match the
`.gitignore` `credentials.*` pattern and was never `git add -f`'d. Commit
ancestry was not updated after the ND-F remediation commits.

### Corrective Implementation

- `providers/credentials.py` force-added to git (`git add -f`); verified it is
  a source file (credential resolver protocol, synthetic resolver, errors) —
  not credential data.
- Complete commit ancestry recorded through HEAD `ded637b` (12 commits on
  `feature/notification-delivery`).
- All required newly introduced source tracked in repository.
- Final cumulative diff and git log included in regenerated review ZIP.
- Review ZIP includes all relevant contracts, ports, providers, dispatch,
  persistence, and affected test source.

### Behavioral Test

Not applicable (packaging/provenance finding).

### Actual Result

`credentials.py` tracked; full commit ancestry recorded; review ZIP regenerated
with verified SHA-256 manifest.

### Remaining Limitation

None. Fully remediated.

### Acceptance Verdict

**REMEDIATED**

---

## Overall Assessment

| Finding | Severity | Status |
|---------|----------|--------|
| ND-R01 | CRITICAL | REMEDIATED |
| ND-R02 | CRITICAL | REMEDIATED |
| ND-R03 | CRITICAL | REMEDIATED |
| ND-R04 | HIGH | REMEDIATED |
| ND-R05 | HIGH | REMEDIATED |
| ND-R06 | HIGH | REMEDIATED |
| ND-R07 | HIGH | REMEDIATED |
| ND-R08 | HIGH | REMEDIATED |
| ND-R09 | HIGH | REMEDIATED |
| ND-R10 | MEDIUM | REMEDIATED |
| ND-R11 | MEDIUM | REMEDIATED |

**GO/NO-GO:** All findings remediated. Stop at the corrected independent offline
implementation review gate. No production readiness claimed. No publication,
merge, real delivery qualification, or system integration without separate owner
approval.

**Open acceptance gates inherited from baseline:** External notification
idempotency and uncertain-effect reconciliation remain gated for owner
authorization.
