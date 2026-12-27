# Dashboard Frontend final installed-wheel qualification

28 December 2026 · Windows synthetic offline freeze · Final independent review

The Dashboard Frontend is frozen at
`2f907057a230d86f54818c3564c363701dbd86a0` for Windows synthetic offline
use. This is the exact candidate built and installed. The comparison
starts at `c2cfc75de5c1a0334a17e2a0556bd48f174dded3`, which documents the
accepted DM-8 freeze. The freeze record adds documentation and local
review artifacts. The qualified product commit is unchanged.

| Item | Verified result |
| --- | --- |
| Runtime and tools | Standard CPython **3.14.11** on Windows AMD64, uv **0.13.14**, Chromium **159.0.8154.113** |
| Wheel | `trishul_v2-0.1.0-py3-none-any.whl` |
| Reproducibility | Two builds from separate extracts of the same pinned Git archive were byte-identical. Both used the locked build backend and the same source date epoch. |
| Wheel SHA-256 | `0d0aee1529b501a3251949d53a3524759a72908aca3d0547ab04a4b0f97d0638` |
| Offline dependencies | The exported lock matched the accepted DM-8 requirements. All 25 bundle wheel hashes and license declarations verified. The isolated environment matched all 24 Windows dependency distributions and passed dependency consistency for 25 installed distributions including TRISHUL. |
| Installed provenance | 200 wheel RECORD payloads matched the installed bytes. Packaged Python also matched the Git snapshot. The noneditable installation identified the qualified local archive and resolved the tested product imports from its own site-packages. |
| Browser assets | The installed shell HTML, theme CSS and client JavaScript have recorded digests. The monitoring inline script matched its CSP SHA-256, and the monitor retained the opaque sandbox policy. |
| Installed regressions | **721 passed**, including all 719 source case IDs and both installed-only import probes. Zero failures, errors or skips. |
| Chromium | All five installed-wheel browser workflows passed. The integrated frontend was inspected at 1440 × 1000 and 390 × 844 in Dark and Light. |
| Freeze documentation | The handoff and historical-gate regression passed again against the updated documents. |

## DM-1 through DM-8 authority and recovery

The source comparison allows only the known seven presentation files and
three test files between the accepted DM-8 checkpoint and the qualified
frontend. The unified constructor, principal binding, command handler,
HTTPS composition and CSP declarations match the DM-8 syntax trees. The
presentation request still authenticates and projects the same permitted
scopes before invoking the renderer. The installed fixtures exercised
the following boundaries.

| Freeze | Installed evidence |
| --- | --- |
| DM-1 credentials | Destination and operation affinity, verification and association, protection and retirement checks, redaction, and held provider effects without replay. |
| DM-2 configuration | Immutable version history, independent approval, exact application evidence, stale requests and held unknown outcomes. Chromium showed **Superseded** with desired v2 and applied v1 after reload. |
| DM-3 management API | HTTPS, login and reauthentication, grant isolation and withdrawal, CSRF and request admission, original receipts, and inspection after response loss or reload. |
| DM-4 account registry | Nine-step onboarding, scoped registration and version editing, independent read and mutation permissions, and separate holds during reopen. |
| DM-5 module workspace | Chromium opened all 11 catalog views. Tests exercised grant-filtered reads, exact typed previews, bounded audit, and no preview persistence. |
| DM-6 RulesWatcher | Independent proposer and reviewer, one disabled synthetic registration, original-effect lookup, and budget preview without write authority. |
| DM-7 Launcher and monitoring | Scoped read-only monitoring, bounded diagnostics, inert start and stop, lock and generation checks, and original-owner recovery. |
| DM-8 unified workflow | The installed HTTPS fixture exercised onboarding through approvals and application, module preview, monitoring and inert Launcher. Reopen recovered the original Launcher and RulesWatcher effects while retaining the independent uncertain credential hold. |

## Review artifacts

The review package is in the frontend worktree under
`.foundation/frontend-wheel-final/review/`. It contains the qualified
wheel, reproducible commands, logs, Chromium screenshots, commit
provenance and the candidate patch. The patch replays from the accepted
DM-8 documentation checkpoint to the freeze record tree. The archive
manifest maps every payload to its SHA-256. The external checksum file
covers the ZIP, the standalone manifest and the wheel.

Qualification used synthetic fixtures, disposable loopback HTTPS and
the existing offline wheel bundle. The first installed run passed 720
cases and exposed a missing RulesWatcher seed CSV in the test snapshot.
The qualification runner restored the tracked CSV from the pinned commit.
The affected case passed in isolation before all 721 cases passed on a
full rerun. The wheel and product source were unchanged. Linux,
operational TLS and hosting, native credential custody, live delegates,
broker and runtime integration, protection
continuity, physical durability, and production qualification remain
open under the [DM-8 operational gates](../DM8_FINAL_QUALIFICATION_MATRIX.md).
Independent final review is the next gate.
