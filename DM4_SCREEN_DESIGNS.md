# DM-4 screen designs

## Workspace and navigation

An Accounts entry leads to the authorized account list once a directory
projection exists. The offline fixture experience starts from an authorized
account handle. Show an unavailable directory message when no projection is
installed. Never derive an account list from monitoring or from handle guesses.
Use compact rows with alias, account type, desired/applied versions, effective
execution state and hold indicator. Clearing search restores the authorized
view. An empty result and an unavailable directory have distinct messages.

```text
Accounts                                      New account [gated]
Account alias        Type          Execution          Configuration
Fixture A            Evaluation    Disabled           Desired 2 / Applied 1

Fixture A     Execution disabled     Recovery required
Overview   Configuration   Credentials   Rules & strategy   Audit
Desired v2  Awaiting outcome     Applied v1  Confirmed
[View original receipt] [Inspect recovery]
Pause [gated]   Resume [gated]   Archive [gated]
```

Only explicitly fixture-backed account context can launch the first
offline wizard. The eventual directory design and New account button show
their prerequisites in text. Detail is reachable with an authorized opaque
handle. All actions render from current authoritative state and scope.

## Nine-step onboarding

The stepper uses ordered step names, progress text and a single primary
action. Back preserves non-secret inputs in memory. On narrow screens use
one column and retain the active step name. Every validation error has a
message, field association and focus target. Status and hold information
uses text, not color alone.

| Step | Screen and primary action | Blocking and unavailable states |
|---|---|---|
| 1. Platform and account type | Choose platform, broker, server and account type; display available combinations and fixture environment. Continue. | Changing platform or broker clears dependent selections. Unknown catalog entry and live connection stay unavailable. |
| 2. Account identity | Enter alias, account number, optional login ID and currency. Review masked immutable identity. Continue. | Show conflict without revealing another account. A preprovisioned scope is required for v1 actions. |
| 3. Credentials | Use one purpose-specific, masked form. Submit synthetic credential with recent authentication. Display only redacted handle status on success. | Clear the input on submit, navigation and expiry. On ambiguous result, open original receipt and lock additional writes. A write is a separate durable action even if the wizard is later cancelled. |
| 4. Validation | Show required fields, dependency checks and account preview. In the frozen workflow run local structural validation here; run server validation at final review after draft creation. | Separate advisory checks, typed server verdicts and pending registry validation. |
| 5. Verification | Verify the scoped credential handle using synthetic provider verification. Display verification outcome and its interpretation. | Failure, unavailable or unknown leaves the check unresolved. No claim of broker connection or permission verification. |
| 6. Prop-firm rules | Select a fixture classification and preview firm/program/phase and published revision. Show rule, override proposal and effective policy in adjacent rows. | Missing published or compatible revision remains unresolved. Override writing and policy publishing stay gated. |
| 7. Strategy compatibility | Review a fixture strategy revision and its compatibility checks. Continue with a disabled draft or resolve missing inputs. | Unknown, stale or incompatible evidence cannot enable execution. No strategy attachment command in v1. |
| 8. Execution permissions | Show “Execution disabled” with a short explanation and a separate protective-obligation row. Continue. | No enable control in the onboarding path. Resume is an independently gated later action. |
| 9. Review and save | Show masked identity, alias, redacted credential status, rule/strategy evidence and the disabled flag. Save draft. Then show current version and explicit validation, approval and application actions. | Pending returns “Awaiting outcome” with the receipt. Stale ETag requires reload and review. A fixture draft is labelled as such. No automatic apply or incomplete combined account/credential write. |

```text
Account setup                       Step 9 of 9 · Review and save
Alias               Fixture account
Account identity    Demo / Fixture broker / ••••0042
Credential          Stored · Synthetic verification passed
Policy              Fixture preview · binding unavailable
Strategy            Not assigned
Execution           Disabled
[Back]                                                [Save draft]
```

## Management and review states

| Panel | Content and interactions |
|---|---|
| Overview and edit | Masked immutable identity. Editable alias and permitted desired configuration fields are presented in a versioned edit design, gated until an authorized revision API exists. Future edit shows server current values and the proposed change, then creates a new desired version. |
| Configuration | Show desired and applied separately. Draft, validated, approval requested, approved, rejected, applied, failed and unknown carry explicit labels. Use positive and negative approval actions after fresh auth. Confirm current ETag and desired version before apply. |
| Recovery | Show the original receipt, known state, owner-scoped inspection and any recorded result. Retry a lookup only. The credential and configuration screens use their corresponding recovery actions; a lost acknowledgement is displayed as unknown. |
| Credentials | List explicit known handles within the current session context, with purpose, version, available/revoked state and staged operation status. Rotation or replacement requires explicit entry and confirmation sits behind the trusted handover path. No reveal, export or clipboard affordance. |
| Rules, compatibility and permissions | Present scoped evidence and provenance, flagged as fixture or unavailable where appropriate. Show effective execution status separately from proposed configuration. |
| Audit | Show bounded server state events with timestamps and scoped receipts. When the limit is exceeded show an unavailable message. Historical payload reads, account-wide history and rollback stay gated. |
| Pause, resume and archive | Preview new-risk change, relevant version and evidence requirements. Future archive requires resolved obligations and preserves audit and identity. Unavailable actions show why. Never use credential deletion to pause or archive. |

Session expiry, denied/not-found, timeout, in-progress, unknown, stale version
and service unavailable each have distinct copy. Session expiry clears the
credential form and prompts for sign-in. Post-reauthentication, reload the
scoped detail before offering a write again.
