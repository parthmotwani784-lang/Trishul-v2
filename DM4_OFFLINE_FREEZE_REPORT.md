# DM-4 offline freeze and DM4-R02 correction

The review at `43a6402` found that a read-only registry grant was expanded
into account mutation permissions. The CPython 3.14.11 before-fix test
created a synthetic owned account, withdrew mutation grants, established
a fresh read-only session and submitted a fixture request. An instrumented
credential command boundary observed the unexpected dispatch and stopped it
before any provider effect. The same test now verifies that dispatch is
denied and the directory remains readable.

| Base permission | Registry-derived authority on owned accounts |
|---|---|
| `registry:read` | Directory and account detail, current configuration, redacted credential metadata, bounded audit and receipt read subject to the original command scope |
| `registry:register` | Create a registration and read an original registration receipt. Requires registry read and original ownership |
| `registry:configure` | Create, validate, request approval and revise desired account configuration |
| `registry:credentials` | Write, verify, replace, stage rotation, request protected retirement, and associate the allowed account credential purposes |
| `registry:approve` | Approve or reject the current requested configuration version |
| `registry:apply` | Request application of the exact approved configuration version |
| `registry:recover` | Scoped reconciliation and inspection. Credential recovery also requires the original command scope and receipt ownership |
| Lifecycle | No registry grant projects runtime pause, resume, disable or archive authority |

The registry still requires ownership and its read scope to derive account
grants. Each independent base scope is checked against the current session.
Existing explicit grants retain their defined account, module and purpose
boundaries. The grant change invalidates the previous session and a fresh
session can only exercise currently authorized actions. Tests also check
cross-account isolation, original receipt reads, recovery after withdrawal,
and legitimate operator flows. DM4-R01's separate recovery locators and
all frozen baseline cases stay in qualification.

The freeze applies to synthetic offline use. Registry and credential
permissions authorize offline management effects within that scope.
Lifecycle and operational hosting remain separate authority gates.

Candidate `8ed77a5` passed 635 source tests and 637 noneditable
installed-wheel tests on CPython 3.14.11, including all 633 prior source
cases, two new permission cases, and both installed probes. Strict mypy,
Ruff, formatting, installed import provenance and locked dependency
checks passed. Two locked builds matched SHA-256
`ed7b3b39682c142b8a75ccfc60219c7ad442f5b82006af37316d4a1ec3d8eecb`.
The Chrome fixture completed registration, onboarding, credential
association, revision and reload. Its disposable TLS-key exception is
fixture evidence only. The review archive includes the raw test and
browser records and retains the preceding review archive's checksum.
