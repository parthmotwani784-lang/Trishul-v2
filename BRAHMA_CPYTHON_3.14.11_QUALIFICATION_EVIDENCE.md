# BRAHMA CPython 3.14.11 Qualification Evidence

> Historical B6 record. The current independent review, corrections and remaining gates are in [BRAHMA_INDEPENDENT_OFFLINE_REVIEW.md](BRAHMA_INDEPENDENT_OFFLINE_REVIEW.md). Earlier blanket PASS/completion claims are superseded by that review and its final qualification evidence.


This document records the CPython 3.14.11 qualification evidence for BRAHMA B1–B6
offline implementation. It is kept strictly separate from the original
CPython 3.14.10 evidence recorded in BRAHMA_OFFLINE_IMPLEMENTATION_REPORT.md.

## 1. Interpreter provenance

- Declared baseline: `.python-version` = `3.14.11`
- Interpreter used: `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-brahma\.venv\Scripts\python.exe`
- Version: CPython 3.14.11 (main, Dec 11 2026, 14:20:04) [MSC v.1944 64 bit (AMD64)]
- Interpreter source: read-only use of CPython 3.14.11 executable from
  `TRISHUL-consolidated-offline/.venv/Scripts/python.exe` (another workstream's
  venv was read only; its directory was not modified).
- Dedicated BRAHMA venv created at `.venv` using the 3.14.11 interpreter;
  source venv left unmodified.
- No new interpreter installations performed.

## 2. Environment setup

- Dedicated venv: `.venv` at the brahma worktree root
- Dependency source: existing locked `uv.lock` and `pyproject.toml` (unchanged)
- Install method: `uv sync --offline --frozen` (no network downloads)
- Build-time dependency: `setuptools==84.2.1` installed from uv.lock into the
  dedicated venv for wheel building only (approved locked dependency)
- All 24 locked runtime packages installed offline from local uv cache

## 3. Installed package versions (pip freeze under CPython 3.14.11)

```
aiofiles==25.1.0
aiosqlite==0.21.0
annotated-types==0.8.0
ast_serialize==0.13.1
colorama==0.4.6
duckdb==2.0.1
iniconfig==2.3.1
librt==0.17.0
mypy==2.4.1
mypy_extensions==1.2.0
packaging==26.4
pathspec==1.1.1
pluggy==1.7.0
pyarrow==26.0.1
pydantic==2.14.4
pydantic_core==2.50.5
Pygments==2.21.0
pytest==9.2.0
pytest-asyncio==1.4.0
ruff==0.17.7
setuptools==84.2.1
trishul-v2 @ file:///C:/Users/motwa/Downloads/TradingProjects/TRISHUL-V2-brahma/dist/wheels/trishul_v2-0.1.0-py3-none-any.whl#sha256=ac2f49be17cc53c68d49a2004940e30e7ac9592b06f3ddcacad2cf577c03ee0a
typing-inspection==0.4.5
typing_extensions==4.16.0
tzdata==2026.6
```

All versions match `uv.lock` exactly. `pip check`: no broken requirements.

## 4. Installed-wheel qualification (noneditable)

- Wheel built from brahma worktree at commit `97fa2da`:
  - File: `dist/wheels/trishul_v2-0.1.0-py3-none-any.whl`
  - Size: 451,434 bytes
  - SHA-256: `ac2f49be17cc53c68d49a2004940e30e7ac9592b06f3ddcacad2cf577c03ee0a`
- Build procedure: `pip wheel --no-build-isolation --no-deps --no-index`
  (notification-delivery approved procedure, offline, local artifacts only)
- Editable install uninstalled; wheel installed noneditable
- Import provenance (under wheel install):
  - `trishul.brahma` → `.venv\Lib\site-packages\trishul\brahma\__init__.py`
  - `trishul` → `.venv\Lib\site-packages\trishul\__init__.py`
  (resolves to site-packages, not to `src/`)

## 5. Test results under CPython 3.14.11

### BRAHMA unit tests (162)

```
162 passed in 27.05s
```

Zero failures, zero skips. All 32 mandatory behavioral test cases pass,
plus 4 additional bypass tests discovered during implementation.

### Regression tests (515)

```
515 passed in 83.84s
```

Modules: data_factory, dashboard, notification_system, a24
(features/lifecycle/protected_reservation/registry), rule_evidence, ruleswatcher,
policy_integration, risk_authority, shiva, guardian, multi_account, contract.

Zero regressions introduced. No existing file modified.

### Combined total

```
162 BRAHMA + 515 regression = 677 tests passed, 0 failures, 0 skips
```

All tests ran against the noneditable installed wheel.

## 6. Static analysis under CPython 3.14.11

| Tool | Scope | Result |
|------|-------|--------|
| `ruff check` | `src/trishul/brahma/`, `tests/unit/brahma/` | All checks passed (33 files) |
| `ruff format --check` | same | 33 files already formatted |
| `mypy --strict` | `src/trishul/brahma/` | Success: no issues found in 18 source files |
| `pip check` | dedicated venv | No broken requirements found |

## 7. Git ancestry and checkpoint commits

Baseline: `eb60f493d304a03419e8dfd3364adc8162a50f59`

| Stage | Commit | Scope |
|-------|--------|-------|
| B1 | `987215a` | Contracts, configuration, provider ports |
| B2 | `e9ea1cc` | Ingestion, normalization, validation |
| B3 | `cf2965a` | Freshness, clock integrity, gap detection |
| B4 | `dca7ad2` | Feed lifecycle, reconnection, resource controls |
| B5 | `b3d6974` | Readiness reporting, notification & integration interfaces |
| B6 | `97fa2da` | Offline qualification + documentation (this evidence) |

All commits local only; no push, merge, force-push, or branch reset.

## 8. Separation from CPython 3.14.10 evidence

The original CPython 3.14.10 qualification evidence (test results, static
analysis, interpreter provenance recorded under the TRISHUL-V2/.venv at
CPython 3.14.10) is preserved in BRAHMA_OFFLINE_IMPLEMENTATION_REPORT.md,
sections 3–5, and is not modified by this document. The 3.14.10 evidence
remains the record of the initial B1–B6 implementation qualification; this
document is the record of the exact-baseline CPython 3.14.11 requalification.

## 9. Offline-only scope verified

- No real market-data connections, MT5, broker, demo/live orders
- No historical archive access or modification
- No new dependencies; no network downloads
- No modifications to frozen V11, A24, SHIVA, MT5 adapters, Dashboard
  Management, Notification System, Phase 7.7, or Night Backtester
- No cross-worktree changes
- Synthetic providers offline-only; deterministic fixtures

Stop point: independent BRAHMA offline implementation review gate. No
operational integration or production promotion authorized.