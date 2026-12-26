# Notification Delivery — External Test Plan

**Workstream:** Notification Delivery (A5)
**Branch:** feature/notification-delivery
**Baseline:** eb60f49 (origin/main reviewed consolidated baseline)
**Date:** 2026-12-26
**Status:** Complete — 72 tests implemented and passing

## Test file

`tests/unit/notification_system/test_external_providers.py` — 72 tests across three provider classes.

## Test method

Actual provider implementations with injected synthetic transports and disposable fixtures. No mocked success substituted for actual provider behavior; no real external delivery (no real Telegram messages, emails, or webhook requests); no real credentials (synthetic fixtures/credential references via `SyntheticCredentialResolver`).

## Requirements coverage

| Requirement | Telegram test | SMTP test | Webhook test |
|---|---|---|---|
| Successful provider acceptance | test_success_returns_success_attempt_with_message_id | test_successful_send_returns_success_attempt | test_successful_post_returns_success_attempt |
| Permanent rejection | test_invalid_credentials_401..., test_forbidden_403..., test_invalid_recipient_400..., test_other_4xx... | test_recipient_550..., test_auth_failure_535..., test_permanent_5xx_after_data... | test_forbidden_403..., test_not_found_404..., test_other_4xx... |
| Temporary failure | test_server_error_5xx..., test_rate_limit_429... | test_transient_4xx_before_data..., test_transient_4xx_after_data... | test_server_error_5xx..., test_rate_limit_429... |
| Rate limiting | test_rate_limit_429_is_retryable_unavailable | — | test_rate_limit_429_is_retryable_unavailable_with_retry_after |
| Invalid recipient | test_invalid_recipient_400..., test_validate_recipient_structure | test_recipient_550..., test_validate_recipient_structure | test_validate_recipient_structure (incl. overlong 2000 chars) |
| Invalid credentials | test_invalid_credentials_401..., test_forbidden_403... | test_auth_failure_535..., test_tls_failure... | test_forbidden_403..., test_missing_credential_with_auth... |
| Missing/unavailable credential reference | test_missing_credential_reference... | test_missing_credential_reference... | test_missing_credential_with_auth... |
| Malformed provider response | test_malformed_json_response... | — | test_malformed_json_response_is_success_not_rejection |
| Connection timeout before dispatch | test_connect_timeout_before_dispatch_is_retryable | test_connect_timeout_before_dispatch_is_retryable | test_connect_timeout_before_dispatch_is_retryable |
| Ambiguous timeout after possible dispatch | test_ambiguous_timeout_after_possible_dispatch_is_unknown | — | test_ambiguous_timeout_after_possible_dispatch_is_unknown |
| Lost acknowledgement | test_lost_acknowledgement_is_unknown_not_retried | — | — |
| Provider acceptance followed by persistence failure | (covered by durable claim-recovery reuse; documented in contract) | — | — |
| Concurrent dispatch attempts | test_concurrent_delivery_attempts_complete | test_concurrent_delivery_attempts_complete | test_concurrent_delivery_attempts_complete |
| Duplicate delivery identity | test_duplicate_identity_for_same_notification_and_attempt | test_duplicate_identity_for_same_notification_and_attempt | test_duplicate_identity_for_same_notification_and_attempt |
| Restart and recovery | test_restart_recovery_new_instance_recovers | test_restart_recovery_new_instance_recovers | test_restart_recovery_new_instance_recovers |
| Bounded retry exhaustion | (retryable ProviderUnavailableError; bounds enforced by NotificationManager claim-recovery) | — | — |
| TLS verification failure | — | test_tls_failure_is_configuration_error, test_starttls_not_advertised_is_configuration_error | (ssl.create_default_context always) |
| Oversized messages/responses | test_oversized_message_raises_payload_too_large | test_oversized_message_raises_payload_too_large | test_oversized_response_bounded_read |
| Unsafe webhook destinations | — | — | test_unsafe_http_destination_rejected |
| Unsafe redirects / DNS changes | — | — | test_redirect_3xx_is_configuration_error_no_follow |
| Partial SMTP recipient acceptance | — | (recipient-level 550 → RecipientNotFoundError) | — |
| Secret redaction | test_secret_redaction_in_errors_and_metrics, test_response_data_redacts_chat_id | — | test_secret_redaction_in_error_text |
| Multiple notification destinations | test_multiple_destinations_delivered_independently | test_multiple_recipients_each_delivered_independently | test_multiple_destinations_delivered_independently |
| Provider isolation when sibling fails | test_provider_isolation_when_sibling_fails | test_provider_isolation_when_sibling_fails | test_provider_isolation_when_sibling_fails |
| Existing manager defaults unchanged | (config disabled by default; enabled_providers gating) | — | — |
| Notification failure does not block producer | test_delivery_failure_does_not_block_producer | test_delivery_failure_does_not_block_producer | test_delivery_failure_does_not_block_producer |
| Existing notification lifecycle regression | \multicolumn{3}{c}{Full suite tests/unit/notification_system/ — 179 passed} |

## Environment and execution

- Python 3.14.10, venv `.venv\Scripts\python.exe`
- `unset VIRTUAL_ENV; export PYTHONPATH=src; export PATH="$PWD/.venv/Scripts:$PATH"`
- `pytest == 9.2.0`, `pytest-asyncio == 1.4.0`, `asyncio_mode="auto"`
- `pytest -q tests/unit/notification_system/test_external_providers.py` → 72 passed

## What is intentionally NOT tested (out of scope, gated)

- Real external delivery to Telegram, SMTP, or webhook endpoints
- Real credentials or production credential store
- Production network egress / proxy / firewall behavior
- Dashboard Management UI screens
- Load/performance at production volume

## Evidence

- `docs/notifications/evidence/pytest_external_providers.txt` — 72 passed
- `docs/notifications/evidence/pytest_full_notification.txt` — 179 passed
