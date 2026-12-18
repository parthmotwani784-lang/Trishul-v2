# Dashboard V2 simplification: before / after

Revision base: `c10e052`; accepted visual reference: `eb60f49`.

These are actual captures from the existing fixture and unified-runtime viewers. Seven key pages are included at 1440×900 and 390×844. All fifteen pages were checked at four viewports in both modes before and after (240 page/viewport checks; 120 for the revised frontend). Full capture matrices remain in the ignored local review directory; the selected 56 screenshots keep this review compact.

[Accepted dashboard visual reference](../dashboard-v2/before/overview-1440.png) · [Change and verification report](../../DASHBOARD_V2_FRONTEND_SIMPLIFICATION.md)

## Synthetic fixture

| Page | Before desktop | After desktop | Before mobile | After mobile |
| --- | --- | --- | --- | --- |
| Overview | [Before](before/overview-1440.png) | [After](after-fixture/overview-1440.png) | [Before](before/overview-390.png) | [After](after-fixture/overview-390.png) |
| Accounts | [Before](before/accounts-1440.png) | [After](after-fixture/accounts-1440.png) | [Before](before/accounts-390.png) | [After](after-fixture/accounts-390.png) |
| Risk | [Before](before/risk-1440.png) | [After](after-fixture/risk-1440.png) | [Before](before/risk-390.png) | [After](after-fixture/risk-390.png) |
| Shiva | [Before](before/shiva-1440.png) | [After](after-fixture/shiva-1440.png) | [Before](before/shiva-390.png) | [After](after-fixture/shiva-390.png) |
| Night | [Before](before/night-1440.png) | [After](after-fixture/night-1440.png) | [Before](before/night-390.png) | [After](after-fixture/night-390.png) |
| Notifications | [Before](before/notifications-1440.png) | [After](after-fixture/notifications-1440.png) | [Before](before/notifications-390.png) | [After](after-fixture/notifications-390.png) |
| Audit | [Before](before/audit-1440.png) | [After](after-fixture/audit-1440.png) | [Before](before/audit-390.png) | [After](after-fixture/audit-390.png) |

[Before browser results](before/browser-results.json) · [After browser results](after-fixture/browser-results.json)

## Actual unified offline runtime

| Page | Before desktop | After desktop | Before mobile | After mobile |
| --- | --- | --- | --- | --- |
| Overview | [Before](before-runtime/overview-1440.png) | [After](after-runtime/overview-1440.png) | [Before](before-runtime/overview-390.png) | [After](after-runtime/overview-390.png) |
| Accounts | [Before](before-runtime/accounts-1440.png) | [After](after-runtime/accounts-1440.png) | [Before](before-runtime/accounts-390.png) | [After](after-runtime/accounts-390.png) |
| Risk | [Before](before-runtime/risk-1440.png) | [After](after-runtime/risk-1440.png) | [Before](before-runtime/risk-390.png) | [After](after-runtime/risk-390.png) |
| Shiva | [Before](before-runtime/shiva-1440.png) | [After](after-runtime/shiva-1440.png) | [Before](before-runtime/shiva-390.png) | [After](after-runtime/shiva-390.png) |
| Night | [Before](before-runtime/night-1440.png) | [After](after-runtime/night-1440.png) | [Before](before-runtime/night-390.png) | [After](after-runtime/night-390.png) |
| Notifications | [Before](before-runtime/notifications-1440.png) | [After](after-runtime/notifications-1440.png) | [Before](before-runtime/notifications-390.png) | [After](after-runtime/notifications-390.png) |
| Audit | [Before](before-runtime/audit-1440.png) | [After](after-runtime/audit-1440.png) | [Before](before-runtime/audit-390.png) | [After](after-runtime/audit-390.png) |

[Before browser results](before-runtime/browser-results.json) · [After browser results](after-runtime/browser-results.json)

## Verification artifacts

- [Final installed-wheel acceptance output](acceptance.txt)
- [Runtime restart preservation checks](runtime-recovery.json)
- [Measured Overview screenshot dimensions](layout-measurements.json)

Runtime financial values remain unknown when the existing source does not provide them. The fixture history is explicitly synthetic. No screenshot supplies evidence of live trading, broker connectivity, new upstream functionality or production acceptance.
