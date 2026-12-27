# DM-4 scoped offline implementation

DM-4 implements the nine-step setup and account detail screens over a
preprovisioned synthetic account. The package contains a server-owned
fixture binding, browser markup, CSS and same-origin client. The test host
exercises real HTTPS and DM-3 operations without changes to frozen
credential, configuration, management API or dashboard source.

The UI supports typed conditional selections, a masked immutable account
identity, alias and configuration draft submission, purpose-specific
credential entry, synthetic verification, rule/compatibility preview,
execution disabled, configuration validation, approval or rejection,
explicit application, desired and applied version labels, scoped receipt
lookup and bounded audit. Staged credentials and retirement requests reuse
the existing service, including its trusted protection requirements.
No account directory or registration is synthesized.

The final local candidate is `6f75603`. After a draft is recorded, the form
shows its alias read-only and does not misrepresent revisiting the form as
a rename. The current projection does not expose alias text for a known
configuration reopened by handle. The detail screen reports it unavailable
instead of rendering a local draft value as authoritative.

## Qualification evidence

The final CPython 3.14.11 candidate passed **623 source tests** and
**625 installed-wheel tests**. This includes all 617 frozen qualification
cases, six new fixture integration cases and both installed probes. Strict
mypy, Ruff lint and format, locked dependency checks and install provenance
passed. Two wheel builds matched SHA-256
`3d2ee0b97c84afd87e0145615e20fd63885fba5c1b8eda4cf152bf371d5f0939`.
Isolated imports of `trishul` and the four UI modules matched wheel bytes
under the dedicated environment's `site-packages`. The review ZIP contains
the raw qualification output.

A disposable Chrome run at `6f75603` exercised all nine screens, rejected
a mismatched platform choice, verified focus and keyboard activation,
stored and verified a fixture credential, then saved, validated, approved
and applied its disabled account draft. The browser test read bounded
audit, checked the recorded alias was read-only, checked an empty browser
storage footprint, signed out and captured desktop and narrow layouts.

The project remains at the independent offline implementation review and
registry extension approval gate. The capabilities and browser serving
constraints are listed in the [remaining gates](DM4_REMAINING_CAPABILITIES.md).
See the [screen evidence](DM4_SCREEN_ACCEPTANCE_MATRIX.md) and
[security qualification](DM4_SECURITY_QUALIFICATION_REPORT.md).
