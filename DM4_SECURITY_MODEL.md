# DM-4 security model

The DM-4 browser is an untrusted presenter. DM-3 owns identity, session,
authorization, validation, state and receipt decisions. The initial
qualification environment uses disposable fixtures and explicit local TLS
trust. A future serving component must provide the management assets on the
same trusted HTTPS origin through an approved delivery boundary. The frozen
management API does not ship the frontend or an arbitrary static-file server.
Monitoring sessions and management sessions remain independent.

| Risk | Design control and acceptance evidence |
|---|---|
| Cross-origin requests and clickjacking | Preserve exact Host/Origin checks and existing Secure, HttpOnly, SameSite=Strict cookies. Keep CSRF in memory and attach it to each mutation. Propose restrictive CSP and frame denial for UI assets. Verify real browser rejection and cookie isolation before enabling browser deployment. |
| Unauthorized action or account leakage | Server rechecks principal, grant epoch, verifier, account, module, purpose and original action scope. Never treat a handle as a capability. Follow v1 non-disclosing denial behavior. Omit buttons on denied scope, but test direct requests and cross-tab stale grants. |
| Secret exposure | Use a dedicated purpose-specific write-only form, escorted by recent authentication. Send only to the credential route over verified TLS. Clear input on submit, expiry, back, navigation or cancellation. Never place credential data in URLs, drafts, storage, service worker caches, diagnostics, analytics, title or accessibility announcements. Disable request-body capture and render allowlisted errors only. After credential submission show metadata and receipt only. |
| Stale state and duplicate work | Send the server ETag and exact desired version on routes that require them. Generate one UUIDv4 key per idempotent command and keep the non-secret key and receipt locator in authenticated session memory. After a refreshed session, recovery can use the original locator if available to the owner. Without it, report the lookup limitation and keep uncertain actions held. |
| Lost response or partial effect | For an unknown result, use the scoped receipt lookup, configuration reconciliation or credential original-receipt recovery. A lookup absence is not proof of no effect. No fresh mutation or handover bypasses a hold. No client evidence or manually entered verdict can release a hold. |
| Unsafe permission changes or rule override | New accounts are disabled at both DTO and UI. Show effective execution and protective obligations separately. Pausing must leave protected exits under their own authority. Resume and archive require separate trusted evaluation. Do not make automatic permission changes based on fixture compatibility, credentials or applied configuration. |
| Unsafe version or audit disclosure | Read scoped current versions and bounded redacted audit only. Mask account identifiers outside the authorized entry step. Older versions, exports and ledger access require explicit projections. Render labels, descriptions and error codes as text. |

Current recovery contracts are distinct. Configuration reconciliation uses
the original application evidence through `POST /configurations/{c}/reconciliation-requests`
with version, original state read, ETag, idempotency key and recent
authentication. Credential receipt inspection uses
`POST /operations/{receipt}/recovery-inspections` with CSRF and an empty
object, original receipt ownership and current grants. Rotation inspection
by staged handle is separate. None performs a browser-directed retry of an
original credential effect.

Threat scope includes stale sessions, malicious form inputs, competing
operators, leaked opaque handles, interrupted HTTP, stale policy evidence
and untrusted browser origins. Production trust, same-OS-user isolation,
TLS asset rotation, browser profile qualification, native secret custody and
production authority persistence remain separate gates.
