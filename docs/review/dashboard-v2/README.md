# Dashboard V2 screenshot review

All captures use synthetic offline evidence. Standalone fixtures provide labelled illustrative histories; runtime captures use actual reconciled synthetic lifecycle evidence and retain missing-history states.

| Page | Fixture desktop | Fixture narrow | Runtime desktop | Runtime narrow | Unified CLI desktop | Unified CLI narrow |
|---|---|---|---|---|---|
| overview | [1920](after/overview-1920.png) | [390](after/overview-390.png) | [1920](after-runtime/overview-1920.png) | [390](after-runtime/overview-390.png) | [1920](after-unified/overview-1920.png) | [390](after-unified/overview-390.png) |
| workflow | [1920](after/workflow-1920.png) | [390](after/workflow-390.png) | [1920](after-runtime/workflow-1920.png) | [390](after-runtime/workflow-390.png) | [1920](after-unified/workflow-1920.png) | [390](after-unified/workflow-390.png) |
| notifications | [1920](after/notifications-1920.png) | [390](after/notifications-390.png) | [1920](after-runtime/notifications-1920.png) | [390](after-runtime/notifications-390.png) | [1920](after-unified/notifications-1920.png) | [390](after-unified/notifications-390.png) |
| accounts | [1920](after/accounts-1920.png) | [390](after/accounts-390.png) | [1920](after-runtime/accounts-1920.png) | [390](after-runtime/accounts-390.png) | [1920](after-unified/accounts-1920.png) | [390](after-unified/accounts-390.png) |
| risk | [1920](after/risk-1920.png) | [390](after/risk-390.png) | [1920](after-runtime/risk-1920.png) | [390](after-runtime/risk-390.png) | [1920](after-unified/risk-1920.png) | [390](after-unified/risk-390.png) |
| shiva | [1920](after/shiva-1920.png) | [390](after/shiva-390.png) | [1920](after-runtime/shiva-1920.png) | [390](after-runtime/shiva-390.png) | [1920](after-unified/shiva-1920.png) | [390](after-unified/shiva-390.png) |
| journal | [1920](after/journal-1920.png) | [390](after/journal-390.png) | [1920](after-runtime/journal-1920.png) | [390](after-runtime/journal-390.png) | [1920](after-unified/journal-1920.png) | [390](after-unified/journal-390.png) |
| brahma | [1920](after/brahma-1920.png) | [390](after/brahma-390.png) | [1920](after-runtime/brahma-1920.png) | [390](after-runtime/brahma-390.png) | [1920](after-unified/brahma-1920.png) | [390](after-unified/brahma-390.png) |
| vishnu | [1920](after/vishnu-1920.png) | [390](after/vishnu-390.png) | [1920](after-runtime/vishnu-1920.png) | [390](after-runtime/vishnu-390.png) | [1920](after-unified/vishnu-1920.png) | [390](after-unified/vishnu-390.png) |
| night | [1920](after/night-1920.png) | [390](after/night-390.png) | [1920](after-runtime/night-1920.png) | [390](after-runtime/night-390.png) | [1920](after-unified/night-1920.png) | [390](after-unified/night-390.png) |
| simulator | [1920](after/simulator-1920.png) | [390](after/simulator-390.png) | [1920](after-runtime/simulator-1920.png) | [390](after-runtime/simulator-390.png) | [1920](after-unified/simulator-1920.png) | [390](after-unified/simulator-390.png) |
| rules | [1920](after/rules-1920.png) | [390](after/rules-390.png) | [1920](after-runtime/rules-1920.png) | [390](after-runtime/rules-390.png) | [1920](after-unified/rules-1920.png) | [390](after-unified/rules-390.png) |
| data | [1920](after/data-1920.png) | [390](after/data-390.png) | [1920](after-runtime/data-1920.png) | [390](after-runtime/data-390.png) | [1920](after-unified/data-1920.png) | [390](after-unified/data-390.png) |
| system | [1920](after/system-1920.png) | [390](after/system-390.png) | [1920](after-runtime/system-1920.png) | [390](after-runtime/system-390.png) | [1920](after-unified/system-1920.png) | [390](after-unified/system-390.png) |
| audit | [1920](after/audit-1920.png) | [390](after/audit-390.png) | [1920](after-runtime/audit-1920.png) | [390](after-runtime/audit-390.png) | [1920](after-unified/audit-1920.png) | [390](after-unified/audit-390.png) |

The same directories also contain 1440Ãƒâ€”900 and 1366Ãƒâ€”768 screenshots for every page.

Workflow, Notifications, Trade Journal and the reserved Simulator page had no
standalone baseline page; the before captures cover the original eleven pages.

Before redesign: [standalone results](before/browser-results.json), [runtime results](before-runtime/browser-results.json). After redesign: [standalone results](after/browser-results.json), [runtime results](after-runtime/browser-results.json). Each JSON lists page and viewport checks, interactions, HTTP checks and errors.

Measurements: [fixture HTTP](performance-fixture/performance.json), [fixture process resources](performance-fixture/resources.json), [runtime HTTP](performance-runtime/performance.json), [runtime process resources](performance-runtime/resources.json), [matched synthetic contention probe](contention/contention.json).

The third capture mode runs the actual accepted 	rishul.offline supervisor on port 8878 with a real local one-candidate research child. [Unified CLI browser results](after-unified/browser-results.json) and [runtime summary](after-unified/runtime-summary.json) record the additional evidence.
