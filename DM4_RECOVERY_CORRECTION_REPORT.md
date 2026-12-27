# DM4-R01 recovery isolation

At review checkpoint `002dd7a`, a synthetic Chromium test began with an
uncertain credential receipt in the browser and drove the configuration
reconciliation button to an authoritative applied result. The credential
recovery action disappeared. The failing run on CPython 3.14.11 is in
`review/qualification/recovery-failing-before.txt`.

The browser now keeps independent locators keyed by authenticated principal,
account, resource path, command kind and original idempotency key, or by
the explicitly supplied receipt ID when only that locator is available.
When an original receipt ID is known, a different receipt cannot update
or retire its entry. A successful configuration reconciliation refreshes
only the corresponding original application receipt through a read.
Its success cannot retire a credential receipt or another configuration's
locator. A denied or interrupted recovery leaves the original entry
available, and a lost acknowledgement retains the command's original
key. The browser never submits the same mutation automatically.

Chromium regressions exercised a known credential and application receipt
together, lost acknowledgements, denied recovery, session expiry and a
mismatched returned receipt. Real HTTPS tests demonstrated simultaneous
server-side holds: authoritative application reconciliation released only
the configuration receipt, and the uncertain credential remained held
after lookup-only credential inspection. The authenticated browser flow
also reloaded the registry and observed the previous desired/applied state.

Locators are in tab memory. Expiring and reauthenticating the same session
owner can retain them in that tab. A fresh page recovers only from a known
receipt or registration request key, scoped to the current principal.
The durable journal continues to enforce its holds even when browser
memory has been cleared.
