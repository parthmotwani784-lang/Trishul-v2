# TRISHUL V2 — System requirements and capacity planning

Revision 1.0 | 2026-12-14 | Documentation only. Phase 7.7 planning; not a production readiness approval.

## Hardware

| Component | Offline development planning minimum | Recommended development |
|---|---|---|
| CPU | x64, 4 cores | 4–8 cores, modern SSD-equipped host |
| RAM | 8 GB | 16 GB; 32 GB for concurrent research/import |
| Storage | SSD, 30 GB free for software/test workspace | 50 GB free for software/test workspace, plus separate market-data budget |
| GPU | Integrated graphics sufficient | No dedicated GPU required for current risk path |
| OS | Supported Windows x64 or Linux x86_64 | Windows 11 x64 for future MT5 work; Linux for offline CI |

These are engineering estimates, not certified minimums. The current reference development machine class (i5-9300H, 4 cores/8 threads, 16 GB RAM, SSD) is adequate to attempt offline P7.7. No personal device identifiers are retained. The P7.6 synthetic 100-account benchmark sampled peak process RSS 117,878,784 bytes (~112.4 MiB) and database size 9,424,896 bytes (~9 MiB); this excludes full terminal deployment and is not a production memory bound.

## Future concurrent MT5 capacity (unverified planning estimates)

| Accounts | Core software RAM allowance | Total host RAM planning minimum | Preferred total |
|---:|---:|---:|---:|
| 1 | 512 MB | 4 GB | 8 GB |
| 5 | 512 MB | 8 GB | 8 GB |
| 10 | 1 GB | 8 GB | 16 GB |
| 25 | 1–2 GB | 16 GB | 32 GB |
| 50 | 2 GB | 32 GB | 32–64 GB |
| 100 | 2–4 GB | 48 GB | 64 GB |

Total includes OS and assumes separate concurrent MT5 terminal instances; 4 GB is a stripped runtime estimate, not a development recommendation. Terminal charts, history, brokers, EAs, CPU, disk, network and worker topology may materially change capacity. Measure actual process-tree RSS, committed memory, paging, CPU, disk latency, terminal startup and execution skew before sizing. No account count is certified. NT8 requirements are deferred. No hardware purchase required for P7.7.

## Verified repository software baseline

Source of truth: [.python-version](../.python-version), [pyproject.toml](../pyproject.toml), uv.lock and approved offline wheel manifests. Do not install arbitrary newer versions.

| Component | Version / status |
|---|---|
| CPython | 3.14.11 standard GIL, x64; project constraint >=3.14,<3.15 |
| uv | 0.13.14 |
| setuptools | 84.2.1 |
| Pydantic | 2.14.4 |
| DuckDB | 2.0.1 |
| PyArrow | 26.0.1 |
| tzdata | 2026.6 |
| pytest | 9.2.0 |
| Ruff | 0.17.7 |
| mypy | 2.4.1, strict |
| SQLite | Python standard-library sqlite3; record actual linked version per host |
| Financial arithmetic | Decimal and Fraction, exact |
| Historical storage | Parquet, immutable manifests and lineage |

Supported locked environments: Windows AMD64 and Linux x86_64. Use verified binary wheels, pinned hashes, offline installation and existing CI isolation checks. Git and GitHub access for authorized repository work; VS Code or equivalent editor, PowerShell on Windows or shell on Linux. Codex and Claude Code are optional development aids, not runtime dependencies. Existing AI subscriptions are not assumed free. Built-in cProfile, tracemalloc, SQLite tracing and OS resource monitoring are initial profiling tools.

## Architecture and optional technology

Current accepted SQLite reference uses DELETE journal and EXTRA synchronization; WAL + FULL is a P7.7 evaluation candidate, not an approved production setting. Continuous RAM projections, slotted dataclasses, account-affine logical workers and central risk coordination are proposed redesign directions. Preserve durable authorization, policy holds, exact shared risk conservation and recovery. PostgreSQL remains experimental; Redis/Valkey, native rewrite, free-threaded Python and paid cloud infrastructure are not required. MT5 first and NT8 later are future gated adapters; no installation, credentials, connectivity or trading authorized by this document.

## Historical data and storage

Keep market data outside Git and the source tree. Preserve raw archives and canonical daily Parquet with exact reconciliation and manifests. Current migration planning allowance is 70 GB additional space with a 30 GB free-space stop threshold; reserve both on the target volume before starting. Estimates must be updated from verified pilot outputs. Do not delete existing archives, CSV or Parquet without separate approval. Use bounded streaming and avoid concurrent imports during isolated latency benchmarks. Real-data research remains gated by P3-D.

## Validation and operational readiness

P7.7 should report host CPU/OS/runtime/SQLite version, power plan, storage, peak process-tree RSS and system memory, paging, CPU, queue depths, database/WAL size, I/O and latency at 1/5/8/10/25/32/50/100 accounts and 0/20/100 positions. Separate isolated benchmarks from contention tests and record all outcomes. Existing safety and performance gates remain unchanged. Before demo/live, separately validate broker connectivity, account isolation, security, durable recovery, monitoring, backup/restore, power/network resilience and measured terminal capacity. No production SLA or hardware guarantee is implied.

Additional planned software licensing/cloud spend for offline redesign: zero, excluding existing subscriptions, hardware, electricity and development time. Update this document after measured capacity changes; governance and lockfiles take precedence.
