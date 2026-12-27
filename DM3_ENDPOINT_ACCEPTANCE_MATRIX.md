# DM-3 endpoint acceptance evidence

| Area | Offline evidence | Remaining gate |
|---|---|---|
| Login, session and CSRF | Bootstrap, login, CSRF rejection, reauthentication, expiry, grant withdrawal, same-epoch verifier replacement, logout, concurrent challenge consumption and durable throttle | Principal provisioning and browser acceptance |
| Configuration | Scoped reads, foreign account/module/purpose denial, stale ETag, lifecycle credential checks, positive and negative approval, application and original-evidence reconciliation through verified HTTPS | Durable authority and post-reconciliation crash recovery |
| Credential commands | Synthetic write, redacted metadata, verification, one-time reserved dispatch, distinct provider destinations for staging, trusted positive and negative handover, HTTPS revocation and recovery inspection, exact original durable outcomes across restart | Native provider acceptance and evidence for unresolved partial effects |
| Collection and history | Scope enforced and current version accessible by handle | Filtered lists, historical projection and rollback preparation remain unavailable |
| Receipts and journal | Owner reads and scoped HTTPS credential receipt recovery, replay after lost acknowledgement and dropped response, cross-principal holds, restart and competing writer refusal, transactional handle publication and hold release, capacity and corruption refusal | Cross-store configuration recovery and production authorities that survive restart |
| TLS and request admission | Verified loopback TLS, untrusted and wrong-IP certificate refusal, validity windows, bind collision, framing, interrupted body, saturation and worker shutdown | Deployment trust, certificate rotation and browser integration |
| Frozen regression | See [final qualification report](DM3_FINAL_QUALIFICATION_REPORT.md) | Independent offline review |

An expired response deadline returns an unknown outcome when the worker has
started. Cancellation before execution is reported separately. Running shared
calls retain capacity until they return.
