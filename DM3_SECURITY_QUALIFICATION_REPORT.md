# DM-3 security qualification evidence

The focused suite exercised explicit account/module/purpose grants, login CSRF, session rotation, session expiry, grant withdrawal, configuration receipt access and credential redaction. A fixture protection authority issued negative and then positive handover evidence. The original credential remained usable after the negative verdict and was revoked after the positive verdict. The HTTPS integration test used disposable OpenSSL-generated certificates and checked successful TLS, untrusted and wrong-IP certificate rejection, a competing listener bind, invalid Host and Origin, and an invalid GET body. Certificate verification stayed enabled and the test supplied its trust anchor directly.

The request-admission tests cover duplicate framing headers, forwarded authority, unsupported encodings, cross-origin requests and malformed JSON. Throttle decisions persisted when reopening the same journal with its original key.

Independent review remediation verified that replacing a login verifier at
the same epoch invalidates the session. Logout and concurrent challenge
consumption passed. The credential-backed configuration tests refused
revoked references before validation, approval and application. Verified
loopback HTTPS exercised revocation, protection inspection, interrupted
bodies, TLS validity windows and bounded connection, handshake and worker
capacity. TLS asset rotation, native provider behavior and browser profile
qualification remain open. See the [endpoint acceptance matrix](DM3_ENDPOINT_ACCEPTANCE_MATRIX.md).
