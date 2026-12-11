# Phase 1 foundation specification

**Status** Authorized for offline implementation

**Authorization boundary** Phase 0.5 delivered this specification. Phase 1 begins only after the owner approves the applicable decisions and separately authorizes the work.

## Scope and gate

Deliver a reproducible, offline-first Python package foundation, import boundaries, dependency locking, CI, secret hygiene and inert fixture tooling. Limit the initial package to packaging metadata, a minimal import surface and approved test infrastructure. Business contracts, instrument semantics, ledger, services, terminal adapters, bot logic and cloud deployment belong to later authorized phases. The Phase 0 audit and verified source pins remain evidence. [Roadmap](../ROADMAP.md) · [Closure](../migration/13_phase_zero_closure.md)

## Proposed layout

```text
pyproject.toml
<approved toolchain pin and dependency lock>
src/
  trishul/
    __init__.py
tests/
  unit/
  contract/
  integration/
  regression/
  security/
  performance/
  end_to_end/
  support/
  fixtures/
.github/
  workflows/
docs/
```

The import name remains `trishul`. A `src/` layout is proposed to exercise the installed product during tests and avoid accidental imports from the checkout. A root package matches the blueprint path more literally. Approve the physical layout before scaffolding. Create test groups as they acquire tests, with no empty packages for future modules. Keep future `apps/`, `adapters/`, `workers/`, configuration and infrastructure directories at the boundaries in the blueprint. [Blueprint layout](../MASTER_BLUEPRINT.md#proposed-repository-layout)

## Dependency direction

| Layer | Allowed direction and guard |
|---|---|
| Contracts/core | Future versioned shared contracts point inward. Core rules can depend on contracts and standard-library abstractions; prohibit application, worker, external SDK and concrete storage imports. |
| Domain/orchestration | Account, risk, research and decision logic consume inward interfaces. Account and portfolio policy remain separate responsibilities. Reject circular dependencies and unscoped mutable account state. |
| Adapters/infrastructure | Implement ports, convert external events and inject concrete dependencies at composition roots. Importing core must never initialize a terminal, database, network client or environment secret. |
| Apps/workers | Compose capabilities by environment and process role. Offline/research cannot import or activate execution and terminal capability through the research graph. Monitor/report consumers do not mutate the authoritative ledger. |
| Tests | Unit tests own in-memory fixture setup. Integration tests exercise packaged offline composition and deny outbound network. Platform suites are separate and disabled until authorized. |

At Phase 1, inspect imports with a standard-library AST check and add a negative fixture for each enforced forbidden direction. On later phases extend the same check using resolved absolute and relative imports. Consider a dedicated import-graph tool when the package graph justifies the additional dev dependency. Add a fresh-process import test for observable I/O or configuration initialization.

## Candidate tools and version management

| Area | Candidate and rationale | Alternative and approval boundary |
|---|---|---|
| Python | Start review with one owner-approved Python 3.12 patch. A single pinned minor/patch limits drift while the foundation and lock are established. Reevaluate compatibility before admitting real adapters. | Use Python 3.11 to align with Trishul’s historical CI evidence, or a newer approved toolchain after clean-run verification. No support matrix is implied by this proposal. |
| Packaging | Use `pyproject.toml` and setuptools, with a single minimal wheel package. Pin the backend and build requirements through the approved lock workflow. | Hatchling is an alternative if its smaller configuration is preferred. Both require an approved build toolchain. |
| Dependency workflow | Evaluate uv with a lock committed to Git, explicit tool version and dependency groups. Freeze transitive and build dependencies. Keep the production dependency set empty unless the foundation genuinely requires one. | pip-tools plus pinned pip/build and hash-checked per-platform requirements gives a pip-centered alternative. Choose exactly one workflow. |
| Tests and static checks | pytest for fixtures and regression grouping, Ruff for lint and format, and mypy for typed boundaries once imports are in place. Pin versions in the development lock. Use the stdlib for clocks, logging, temporary paths and simple validation first. | unittest and AST checks can cover a minimal dependency footprint. Additional lint/type or security tooling requires a named need and an approved lock change. |
| Deferred stack | Pydantic, FastAPI, DuckDB, Parquet libraries, database drivers, broker SDKs and platform binaries remain candidates for dependent phases. SQLite/PostgreSQL selection stays with A01 and relevant benchmark evidence. | Keep placeholder requirements out of Phase 1. Review dependencies, distribution notices, target wheel availability and supported runtime when a later phase authorizes them. |

Pin build metadata, OS image and actions by researched, reviewed identities once authorized. Check direct, dev, build and transitive versions and licenses into the change review. Resolve dependencies only in an approved preparation job. Keep the runtime and unit test jobs reproducible with a vetted wheel cache or bundle with hashes. The offline job must fail on a cache miss instead of reopening network. Keep lock or environment-tool upgrades in reviewable PRs.

## Offline harness and tests

- Supply static UTC fixtures, an injected fake clock and deterministic seeds where randomness is required. Use named fixture IDs and hash manifests. Use a temporary directory per test and synthetic values with provenance documented alongside the fixture.
- Provide an inert capability sentinel for adapter boundaries. It can record calls and simulate static inputs and errors only when required by the Phase 1 harness. Defer fake-broker behavior, orders, fills and risk to later phases. No real broker package import, process launch, sockets or account config is needed.
- Enforce two layers in CI. A targeted fixture fails on attempted socket/URL/process access where applicable. The execution environment denies outbound broker/network access and uses no platform binaries or trading credentials. Test the denial using an inert sentinel that cannot reach a real destination.
- Separate unit and contract marking from integration and end-to-end. Phase 1 integration means installation/import/configuration and offline isolation. Plan later regression IDs from D01–D16 but add only tests for behavior implemented within authorized scope. Performance suites and platform checks remain opt-in and separate.
- Verify that selected tests were collected. Report command, exit status, count, skips and skipped capability reasons. Never treat a skipped or uncollected suite as validation evidence.

## Configuration, logging and environments

- Resolve non-secret configuration from explicit validated inputs with documented precedence and typed defaults. Initial fixtures select an explicit offline mode. Missing, unknown or contradictory mode is a denial where a capability would be activated. Avoid import-time environment reads for secrets.
- Keep examples synthetic and allowlist them if an ignore rule would exclude them. Use the existing `.gitignore` plus a staged-content review. Keep real secrets in a scoped external store or deployment injection. No actual credentials, personal machine paths, platform config values or market datasets belong in the foundation.
- Select environment from an allowlisted configuration and gate capability at the composition root. Design separate offline/demo/live identities, config locations and storage roots. Phase 1 CI has only offline capability. A later promotion requires environment-specific permission and independent approval.
- Propose structured JSON logs with UTC timestamp, level, event name, schema revision, component, environment, correlation ID and outcome/reason. Record duration from a monotonic timer. Fields use an allowlist and synthetic aliases in tests. Credentials, raw payloads, personal paths and trading account identifiers are omitted. Add redaction fixtures and keep logging independent of risk authorization.

## CI and reproducible development

1. Require an explicitly approved Phase 1 task, a clean checkout and the recorded Python/tool version. Prepare a vetted dependency bundle only when installation and download are authorized. Record hashes and versions. Build and install the wheel into a fresh isolated environment using only that bundle.
2. Static verification runs locked formatter check, lint, type check, import-boundary and staged-content/secret scan. Test verification runs explicit phase-appropriate suites with no external connectivity. Run the wheel-import and configuration isolation checks from outside the source directory. Attest Python/platform, tool and lock hashes and the exact commit.
3. Start the offline acceptance runner on the approved development environment. Propose one Windows and one Linux job if approved toolchain support and infrastructure permit. Use least-privilege read access, pinned actions, no broker credentials, no deployment step, bounded time and artifact retention. Avoid distributing any private fixtures or raw sink output.
4. Developers use the same pin, lock and bundle in a new local virtual environment and repeat the CI check sequence. The repository guide should show the chosen tool commands and cleanup/retry behavior after the toolchain decision is approved. A clean run records dependency source and build/test logs.

## Git workflow, acceptance and rollback

Create a scoped branch from verified `main`, record the authorization and ADR dependencies, and review the PR diff and checks. Prefer narrowly scoped commits. Preserve existing audit and governance history. Protect the publication branch against non-fast-forward history edits and secret/artifact additions. Phase advancement requires explicit owner approval independent of CI success.

| Acceptance item | Required evidence |
|---|---|
| A. Approved scope | Owner recorded the phase authorization, layout, Python/toolchain and lock method, required OS targets and reviewers. Changed paths stay within foundation scope. |
| B. Reproducible offline packaging | Clean build and import of the installed wheel on approved runner targets with network denied and the vetted cache. Repeated builds use the same inputs. Record digests and explain any allowed packaging metadata differences. |
| C. Boundaries and environment safety | Import check and offline negative fixtures pass. Research and tests cannot start terminal/platform or obtain demo/live capability. No trading credentials or process startup on import. |
| D. Quality and secret hygiene | Formatter, linter, type checks and activated test suites pass. CI verifies secret and config handling, reviewed lock provenance, and a clean diff. List commands and actual outcomes in Project Status. |
| E. Rollback and owner review | Reviewed diff, limitations and rollback rehearsal using a clean checkout of the prior known base. Owner independently accepts the Phase 1 exit gate before any Phase 2 work. |

For rollback after merge, create a reviewed revert commit or revert the scoped PR commits. Build and rerun the prior offline baseline, confirm audit and blueprint files are unchanged and record the outcome. Preserve remote history. If sensitive data is detected, halt the push and use the owner's authorized incident handling process.

Phase 0.5 did not run this proposed workflow. Technology choices, exact versions, runner targets and gate thresholds remain pending owner review.


## Owner authorization — 2026-12-11

A01–A10 architecture directions approved. Phase 0 documentation gate accepted for limited Phase 1 offline foundation. Owner authorizes Python 3.12, src layout, uv, setuptools, pytest, Ruff, mypy, Windows/Linux CI and required foundation dependency installation. Exact compatible versions to be pinned and documented. No source ports until rights verified; synthetic fixtures only. Detailed risk policies, runtime evidence, storage selection, platform topology and deployment remain gated. No broker connections or orders. Phase 2 requires separate approval.
