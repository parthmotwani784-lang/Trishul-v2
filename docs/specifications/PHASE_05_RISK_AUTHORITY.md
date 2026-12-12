# Phase 5 Risk Authority and candidate ledger

## Scope and contracts

Phase 5 evaluates synthetic market-order requests in-process. It adds frozen
`RiskRequest`, `SizingInputs`, `CurrencyConversion`, `SyntheticApproval`, and
`BudgetConfig` records. The ledger stores the original request and its SHA-256
with the existing Phase 2 decision, reservation, order intent and outbox
envelope. Phase 2 record schemas and their validation are preserved. The
candidate entry point is `CandidateLedger.reserve`, which computes
authorization inside the write transaction. The Phase 2 persistence protocol
remains an interface for future consumers.

Input fixtures are original and synthetic. Defects D01?D03, D07, D10, D12 and
D15 and the ROLEX Stage 6 audit supplied regression criteria. No legacy code,
real firm rules, production approvals, account data or broker interface are
used. [Audit verification](../migration/12_phase_zero_verification.md)

## Sizing and approval

- Check stop direction, freshness, complete instrument metadata and scoped tick
  valuation. Convert buffered price distance to whole adverse ticks or round
  up to the next tick. Compute loss per lot using the instrument tick value,
  the explicit source-to-account conversion when needed, and account-currency
  round-trip fees. Include the fixed fee. The display pip and broker point
  neither substitute for the tick nor determine money risk.
- Size to the lowest ceiling from the request, account, portfolio, or
  remaining firm headroom. The firm ceiling deducts observed Phase 4 drawdown
  and separately held account exposure. Respect inclusive breach thresholds
  by excluding equality. Floor the order to the volume step and reject below
  the minimum. Cap by maximum quantity. Arithmetic uses exact rational
  intermediates over fixed-point inputs and rounds cash exposure upward to
  0.00000001 account-currency units. Conversion supports account-valued tick
  evidence or one explicit quote-to-account rate.
- Bind evidence to the exact strategy revision, synthetic approval, rule
  digest, account, fenced session and instrument digest. Deny stale or
  missing evidence and unavailable or breached firm replay. Require the
  current snapshot and latest visible firm event to share a timestamp. Cap
  intent expiry by evidence expiry and the firm replay freshness horizon.
  The ledger checks the clock again before writing. Sizing does not compute
  a production margin requirement. Later dispatch must evaluate fresh
  authority, including rule resets and session state, at the point of action.

## Transactions and recovery

The local file uses schema version 1, an application identifier, SQLite STRICT
tables, foreign keys, rollback journal DELETE mode and synchronous EXTRA.
Balances are fixed-point TEXT. Application arithmetic never uses SQLite REAL.
`BEGIN IMMEDIATE` serializes writers before account and shared portfolio
headroom are read. Timeout defaults to 200 ms. Configuration pins a session,
effective firm rule digest, currency and budget revisions and cannot be changed through registration.
The API requires a matching version and a trusted local database on a local
filesystem. Unknown schema versions fail closed. [SQLite transactions](https://www.sqlite.org/lang_transaction.html) ? [SQLite durability settings](https://www.sqlite.org/pragma.html#pragma_synchronous) ? [Python transaction controls](https://docs.python.org/3.14/library/sqlite3.html#transaction-control)

An account-scoped intent ID with the same canonical input returns the original
intent. Changed content records a conflict without changing exposure. Each
write commits both budget updates with the reservation, intent and outbox.
An uncertain result returns no intent. Reopen the ledger and reconcile with
the original request digest before deciding whether to resubmit. The outbox
remains inert.

Execution fixtures must match the original account, session and fencing token.
Confirmed reports supply a broker event ID, event time, order ID and cumulative
quantity. A repeated broker event with equivalent economic content makes no
additional change. Receipt timestamp and local receipt ID can vary on delivery.
Unknown acknowledgement holds exposure and blocks additional reservations for
that account. A partial fill converts the proportion of variable risk plus
the entire fixed fee to committed exposure. A confirmed cancellation releases
only the remainder once its cumulative fill matches the ledger. Rejected or
canceled unfilled intents release all held risk. Expiration never releases
exposure on its own.

This is a single-host dispatch-free prototype. It does not reprice actual fill
risk beyond the modeled stop and buffers, release exposure after a position
close, evolve session leases, or implement production approvals, live order
reconciliation, guardian state, or protective exits. These require separate
acceptance. Process exits and injected SQLite errors exercise recovery.
Production filesystems, disk faults, power cuts and backup restoration are
outside the test evidence.

## Storage selection and rollback

Phase 2.5 recorded SQLite 3.55.0 on Windows and 3.45.1 on Linux under the same
Python pin. The candidate uses shared SQLite features and keeps rollback
journaling on both hosts. The older Linux version makes assuming current WAL
fixes unsafe. [Runtime baseline](PHASE_02_5_RUNTIME.md) ? [SQLite WAL release notes](https://www.sqlite.org/wal.html#the_wal_reset_bug)

Stop all writers before taking a copy of a cleanly closed database. Keep
the working database outside Git. To revert this
candidate, leave its PR unmerged or revert the implementation in a reviewed
PR, then run the same installed-wheel acceptance checks. Retain the version 1
file separately so its immutable records remain available to the candidate
reader. There is no supported in-place migration, downgrade, reset or
post-rollback release of held exposure. Final storage selection remains an
owner gate.

## Windows reservation benchmark

Run the following command with the installed candidate wheel and pinned test
requirements from the verified offline bundle.

```powershell
rtk proxy .foundation/delivery-p5/Scripts/python.exe -I -B tests/unit/test_risk_authority.py --benchmark
```

The laptop ran Windows 11 build 26300 with an Intel Core i5-9300H (4 cores,
8 logical processors), CPython 3.14.11 and SQLite 3.55.0. Each run used a fresh
database on the local Windows temp volume, one unmeasured warm-up commit, then
500 unique reservations for one synthetic account. Four workers issued calls
concurrently through separate connections. Timings use the monotonic clock
around each call and include connection setup, lock waits, validation and
writes. Percentiles use nearest rank across all calls, including busy
responses. The benchmark uses a 500 ms SQLite busy timeout and performs no
retries. End-to-end latency includes work outside SQLite's busy handler.

| Workers | Committed | Busy | p50 ms | p95 ms | p99 ms | Max ms |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 500 | 0 | 16.428 | 20.924 | 24.467 | 27.156 |
| 4 | 486 | 14 | 17.230 | 297.651 | 673.154 | 766.070 |

The contested run observed busy returns and substantially higher tail
latency. This single local run provides no production SLO, power-loss proof,
or cross-platform latency comparison.
