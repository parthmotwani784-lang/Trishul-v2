# Phase 3 — Historical tick acquisition plan

## Scope and evidence

The target is XAUUSD first, then EURUSD, GBPUSD and USDJPY, for the half-open UTC interval `[2021-01-01T00:00:00Z, 2026-01-01T00:00:00Z)`. This covers 1,826 UTC days and 7,304 instrument-day slots. These are calendar slots, with actual trading sessions and coverage still to verify. The owner authorized one XAUUSD source-month download as a pilot exception, under the original 100 MiB and 15-minute caps, with validation of one UTC day. Bulk transfer requires separate budget approval and verification of the provider's supported bulk method and applicable limits.

| Candidate | Checked evidence | Pilot or bulk consequence |
|---|---|---|
| HistData Generic ASCII Tick | Public catalog reached from the workspace. All 60 target months are listed for each of the four symbols. Its FAQ describes downloading, merging and importing for backtesting. The format specifies fixed UTC−05:00 timestamps, millisecond resolution and bid/ask. | Preferred candidate for private research through the provider's ordinary free website. The pilot used the published monthly form. Source-specific attribution and any bulk automation terms must be recorded before automated bulk runs. [FAQ](https://www.histdata.com/f-a-q/) · [Format](https://www.histdata.com/f-a-q/data-files-detailed-specification/) · [XAUUSD December 2025](https://www.histdata.com/download-free-forex-historical-data/?/ascii/tick-data-quotes/xauusd/2025/12) |
| Exness | First-party guidance describes free bid/ask archives for backtesting. Its supported day selector is limited to the current month. The public tick-history page returned HTTP 403 from this workspace. | Access and a supported day within the target are unverified. Keep the provider and account-type suffix in lineage if this feed is approved later. [Public archive](https://www.exness.com/tick-history/) · [Provider guidance](https://www.exness.com/blog/product/exness-tick-history-bid-ask-prices/) |
| Dukascopy and downstream mirrors | The provider documents legacy hourly BI5 data, and its website terms restrict database construction and redistribution. The previously reviewed legacy HTTPS route still lacks provider confirmation for project use. A downstream dataset card or software license does not verify the original feed rights. | Keep the existing bounded adapter available for a provider-approved route. The S3 fallback is unused. [Archive guide](https://wiki.dukascopy.com/en/development/data-export/) · [Terms](https://www.dukascopy.com/swiss/english/legal-pages/terms-of-use/) |
| Existing local history | The relevant local Parquet files located by filename were labelled M15, M30, H1, H4 or D1, plus a manifest. | No existing local five-year bid/ask tick input with verified provenance was identified. |

The initial HistData metadata check found all 240 target links and the four December 2020 boundary links. The separate XAUUSD December 2025 status report listed 22 gap events with a largest reported gap of 3,681 seconds in the source month. The approved pilot below provides direct data evidence for one UTC day.

## Prepare the resumable acquisition

1. **Freeze inputs.** Record provider, exact symbol mapping, archive URLs or catalog references, permitted use, attribution, supported retrieval method and publisher limits. Keep private authorization or download tokens outside Git. Use the source's normal download method and one request at a time. Obtain separate owner authorization if the pilot must download one full archive to validate a single UTC day.
2. **Build the dated inventory.** HistData monthly files use fixed UTC−05:00, so the requested UTC start maps to December 31, 2020 at 19:00 source time. Include the December 2020 boundary archive unless provider evidence establishes the relevant interval is empty. The target ends December 31, 2025 at 19:00 source time, exclusive. Schedule up to 61 source archives per symbol, 244 total. Trim by exact UTC timestamp after conversion. Hourly UTC BI5 has 175,296 possible symbol-hour slots before session filtering. Neither count is evidence of actual file availability or trading coverage.
3. **Checkpoint each archive and day.** Store raw bodies and journals under ignored local storage. Key the journal by provider, symbol, source interval and format version. Track pending, fetching, verified, published, missing and blocked, with transfer bytes, attempts, raw SHA-256, normalized manifest ID and any unresolved gaps. Reserve the byte cap before each attempt. On restart verify existing hashes, skip verified bodies and immutable published versions, and restart incomplete objects from zero unless the provider explicitly supports verified range resumption. Stop on access or rate limits, exhausted budget, rights changes, checksum mismatch or unknown source format. Keep failures visible in the journal.
4. **Publish independent UTC days.** Use the existing Data Factory's exact prices, integrity and causal-query rules. Write each finished partition via atomic publication with source digests, leaving existing readers pinned to prior immutable versions. Reconcile partial boundary days after adjacent archives arrive. A missing archive or tick interval never implies market closure. This plan does not introduce a new provider downloader.

## Pilot validation and budget approval

For the XAUUSD pilot, time the stages separately and measure actual response bytes, elapsed transfer time including waits, decompressed bytes, rows, normalized Zstandard Parquet bytes, staging peak and free-space delta. Record selected UTC day, provider attribution, hashes and exact market symbol. Parse bid and ask as decimal text, preserve simultaneous distinct quotes, distinguish replay from conflicting identities, reject crossed quotes, and verify source timezone and precision against provider evidence. Account for untrusted archives without extracting arbitrary paths. Classify missing intervals against the provider's session schedule. Label event-time availability as a proxy when no receipt timestamp exists.

After normalization compare raw and published counts after explicit duplicate accounting, verify hashes and exact bid/ask round trips, and query DuckDB on both sides of a recorded timestamp to check availability cutoffs. Build closed bid- and ask-based bars, check that future observations cannot change an earlier as-of result, and rerun the inventory against the same private partition to verify idempotence. Report actual UTC coverage and missing intervals by symbol and date. Keep real-data validation separate from offline CI.

| Budget item | Calculation after measurement |
|---|---|
| Network transfer | Sum verified compressed object sizes when published. Otherwise use separate per-symbol estimates from measured source files, with explicit uncertainty and a retry allowance. Maintain an approved byte ceiling enforced by the journal. |
| Peak local disk | Retained compressed objects + normalized Parquet + largest concurrent staging/decompression footprint + retained revisions + filesystem headroom. Stream decompress per archive or day so scratch space does not scale with the whole history. |
| Wall time | Bytes divided by measured effective throughput, plus provider pacing, retry time and measured decode and publish time. Keep per-symbol variability visible. |
| Provider costs | HistData advertises its normal website downloads as free. Paid transfer options are outside scope. |

## Measured XAUUSD pilot and bulk proposal

HistData delivered the December 2025 archive through its official free form. The archive was **57,230,364 bytes** (54.58 MiB), the form page was 31,534 bytes, and the complete acquisition took 48.68 seconds, including 46.93 seconds for the archive request. The archive SHA-256 is `97a05aede81c24541311402ed2b040fd3582a2d8dd905d68214c1cd97d0a8da7`. The ZIP contained a 350,317,710-byte uncompressed CSV with 7,784,838 records across 27 source dates. It was streamed without an extracted CSV on disk. Only **2025-12-10 UTC** was validated and normalized.

The selected day contained **342,432** monotonic bid/ask quotes, with zero crossed quotes or identical adjacent timestamps. The encoded price fields had six decimal places. That precision does not establish the venue's minimum tick size. One internal gap exceeded 60 seconds: 3,612.323 seconds around the hour beginning at 22:00 UTC, which had no observations. This remains an observed gap without provider session classification. Quote sizes were treated as unknown. The 4,809,457-byte Zstandard Parquet matched the existing Data Factory schema and round-tripped exact decimal prices. DuckDB matched the expected causal subset of 171,217 rows. Scanning and selecting the day from the archive took 29.54 seconds, and Parquet write/read and DuckDB validation took 2.23 seconds. These were local private checks using the project's schema and engines. A production HistData importer and automated transport remain pending.

| Planning estimate | XAUUSD only, up to 61 archives | All four, 244 archives using XAUUSD as proxy |
|---|---:|---:|
| Compressed transfer before retries | 3.25 GiB | 13.01 GiB |
| Normalized Parquet | 6.21 GiB | 24.85 GiB |
| Retained raw and Parquet | 9.46 GiB | 37.85 GiB |
| Transfer-only time at observed speed | 0.80 h | 3.18 h |
| Source scan plus Parquet/DuckDB processing model | 1.36 h | 5.44 h |
| Planning ceilings with staging, pacing and retry allowance | 6 GiB transfer, 16 GiB peak disk, 8 h | 24 GiB transfer, 64 GiB peak disk, 32 h, provisional |

Transfer multiplies the measured archive bytes by listed source-month count. Parquet uses measured bytes per selected-day tick multiplied by the pilot month's row count and archive count. The processing model scales the measured archive scan and per-row Parquet/DuckDB timings. Full-window numeric conversion, provider pacing, retries, year-to-year density and archive size variation may increase runtime or disk use. The three FX pairs need their own measurements. The workspace had approximately 341 GiB free after the pilot. The public route charged nothing for the pilot.

## Approved XAUUSD bulk scope and source decision

The owner approved January 2021 through December 2025 XAUUSD only with 6 GiB network transfer, 16 GiB peak local disk, eight hours execution time and zero provider fees. HistData documents free one-file-at-a-time downloads through its web form and advertises FTP/SFTP access for $27 as its bulk transfer option. The reviewed provider material does not document free unattended batch downloads, an API or quantitative request and transfer limits. The website's crawler file does not establish a bulk access agreement. An automated run through the form would not verify the bulk-method condition, and the documented paid option exceeds the approved fee limit. Bulk transfer is blocked pending confirmation of a zero-fee supported procedure and applicable limits, or provision of the archives through an authorized local source. [Free archive workflow](https://www.histdata.com/download-free-forex-historical-data/) · [Provider FAQ](https://www.histdata.com/f-a-q/) · [Published bulk option](https://www.histdata.com/download-by-ftp/)

## Production offline importer

Use the [60-archive download checklist](XAUUSD_HISTDATA_CHECKLIST.md) to save the original Generic ASCII Tick ZIP files from HistData's official download pages. Save each completed file to the permanent data root's `inbox` directory. The Windows default root is `%USERPROFILE%\MarketData\TRISHUL-V2`. A different root can be supplied with `--data-root` or the `TRISHUL_MARKET_DATA_ROOT` environment variable. The root must be outside Git. Keep HistData attribution with the local dataset.

```powershell
& $python -I -B scripts/import_histdata.py import
& $python -I -B scripts/import_histdata.py validate --day 2025-12-10
```

Here `$python` is the accepted project virtual environment with TRISHUL V2 installed. `import` defaults to January 2021 through December 2025 UTC. Its output lists missing months and the exact coverage report path. For a custom window, use `--start` and exclusive `--stop` on the `import` subcommand.

The importer discovers XAUUSD monthly ZIPs by their official filenames and ignores unrelated files and partially named browser downloads. It records local SHA-256 digests in `archive-inventory.json`, rejects different copies of the same month and rejects a changed archive previously pinned in the inventory. The initial digest records the acquired bytes and is not a vendor signature. Keep the original ZIPs in the inbox so replay can verify source integrity. The normalized store, coverage reports and candle files live under `store`. Rerunning the same command checks input and output hashes and reuses completed day checkpoints without decoding or rewriting them. After a crash, confirm no importer is active before removing stale empty local locks, including `.histdata-inbox-sync` when present.

The legacy `--store` and `import --plan` form remains available for explicitly pinned archives in ignored repository storage. Each plan entry provides a `YYYY-MM` source month, a ZIP path relative to the plan, and the expected raw `sha256`.

The importer has no network transport. It verifies raw hashes and ZIP CRC, validates archive members without extracting the CSV, and checks ordered millisecond timestamps, positive exact bid/ask, crossed quotes and malformed rows. The source has no independent per-tick receipt timestamp or reliable quote size. Row ordinals form stable identities within the source month. Repeated prices at the same timestamp are reported and retained when identity does not establish a replay.

Publish one UTC day at a time into the existing immutable manifest store and record a local checkpoint. The first UTC day of the month uses both source months to account for fixed UTC−05:00. The report separates missing source archives, fully supplied days with no observations, and gaps within published days. It assigns no venue session classification to those gaps. On rerun, the importer checks raw digests and the manifest and Parquet hash for each completed checkpoint. Adding missing input or replacing a verified archive can produce a new revision. The existing store can repoint the head to a verified parent. If a process dies with the importer or partition lock held, confirm the previous writer has exited before removing that stale local lock and resuming.

The validation command creates both bid and ask M1, M5, M15, M30, H1, H4 and D1 UTC-day-aligned candles under the private store. These candles are research views using UTC-day boundaries. A venue session calendar still needs source verification. The command reports row counts, timing for the existing integrity-checked DuckDB as-of path, spreads, gaps and repeated timestamps. The timings include file checks, Parquet materialization and Python tick construction. They are not isolated DuckDB execution timings.

## Production validation on the cached XAUUSD archive

The full 2021–2025 UTC inventory used the previously downloaded December 2025 archive and made no new market-data requests. **7,471,965 quotes** were published in **26 daily Parquet partitions** for December 2–31, totaling 106,359,035 bytes. Four supplied Saturdays had no observations. **1,796 UTC days require missing source inputs**, covering 60 of the 61 source archives, including the November 2025 boundary needed for December 1. The published days had 20 internal gaps over 60 seconds, zero repeated timestamps and zero crossed quotes. These are observations from the available archive, with trading-session interpretation still open.

After a controlled interruption, seven durable day checkpoints retained identical hashes and the final importer resumed the remaining days. A complete replay verified the raw and Parquet digests, reproduced the coverage report byte for byte and created no new Parquet files in 3.01 seconds. The first run before interruption took 207.10 seconds. The resumed import took 333.93 seconds, including a second archive scan and checksum verification. These mixed-version, interrupted timings do not establish that the complete five-year workload will finish inside eight hours. The exact limits still apply to any future run.

On December 10 UTC, the complete integrity-checked DuckDB query returned 342,432 ticks in 11.39 seconds. Three noon queries returned the same 137,364 ticks in 4.57, 4.60 and 5.10 seconds. The observed spread ranged from 0.100 to 5.804 USD. For each of bid and ask, the candle counts were M1 1,380, M5 276, M15 92, M30 46, H1 23, H4 6 and D1 1. The largest interior gap that day was 3,612.323 seconds. Real quotes, checkpoints and candle values remain in ignored local storage.

## December 10 query profile

Profiled the same 342,432-row partition on the local Windows machine using the accepted CPython 3.14.11 and DuckDB 2.0.1. Both full-result paths verified the manifest and Parquet SHA-256, read and checked the expected Arrow schema and row count, used the identical two UTC cutoff predicates and sort keys, and materialized identical ordered `Tick` tuples. Each path ran three times in alternating order with a fresh single-threaded connection and external access disabled. The filesystem cache was uncontrolled.

| Stage | Existing DB-API median | Experimental Arrow result median |
|---|---:|---:|
| Manifest and Parquet checksum | 0.019 s | 0.017 s |
| Parquet read and schema/row checks | 0.103 s | 0.105 s |
| DuckDB connect and register | 0.043 s | 0.043 s |
| Execute and fetch result | 6.462 s | 0.290 s |
| Convert result to Python ticks | 4.827 s | 12.568 s |
| Median end-to-end | **11.454 s** | **13.077 s** |

A count-only query with the same cutoff and checks took 0.159 s end-to-end, including 0.008 s for SQL and its single result row. The full-row benchmark is dominated by returning and constructing Python objects. The Arrow experiment moved time into Python conversion and increased total latency, so the production query and integrity controls were retained. [DuckDB result conversion reference](https://duckdb.org/docs/current/clients/python/conversion)
