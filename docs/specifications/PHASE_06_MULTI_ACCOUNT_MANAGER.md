# Phase 6 Multi-Account Manager

## Offline registry and allocation

An immutable synthetic account profile records the exact environment, broker,
server, account, firm/program/phase, rule digest, currency, enabled state,
strategy revisions, instrument grants, risk ceiling and account and portfolio
budget revisions. A newer revision may change eligibility and revokes the
active lease. A separate reviewed change is required to alter a pinned
portfolio, balance ceiling, rule revision, currency or firm scope. Accounts
with different currencies require independent portfolios in this candidate.

Supply one frozen signal and one independently prepared risk request per
eligible account. The allocator visits accounts in canonical identity order.
Duplicate accounts in a batch are ambiguous. Signal ID and account identity
derive the reservation key and a changed request under that key conflicts.
Each account uses its own request ceiling, verified scope, current lease,
financial evidence and Phase 5 transaction. The manager returns committed,
replayed, conflict, denied, busy or unknown outcomes per account and exposes
no order intent as fresh authority. Each eligible account competes for
remaining shared headroom without implicit redistribution. Separate batches
can interleave. Only the ledger makes an atomic budget decision.

The registry and leases are verified against trusted synthetic inputs on the
same host. Authorization reads the current version and lease inside
`BEGIN IMMEDIATE`. The ledger compares actual account balance to gross
firm balance less cumulative fees and account equity to that balance plus
floating P&L, using the final visible sequence at the same timestamp.
External cash flows remain in actual account balance even when neutralized
for the firm drawdown calculation. Missing or inconsistent amounts deny
new risk. Production margin calculation remains gated.

## Fencing and reconciliation

A claim pins one worker and session to the account for a half-open UTC
interval. An exact duplicate claim returns the existing lease without
extending it. An active competing claim returns busy. Expiry, explicit
revocation or a registry revision permits a new higher fencing token.
A reservation must use the latest unrevoked token, and its expiry cannot
exceed the lease expiry. Old intents retain the original token and accept
only reports from the original scoped session. Rotation and revocation leave
reserved and committed exposure in place.

An unresolved ACK holds exposure. A confirming broker observation must pass
the existing account, original session, order identity and cumulative
quantity checks, and its event time must be strictly later than the unknown
receipt. Confirmations without that evidence fail closed. Changed content
under a broker event ID or conflicting confirmed quantities or order IDs
quarantines the account across restarts. If a conflict can affect already
released capacity, the shared portfolio is also blocked. Unrelated eligible
accounts retain their own limits and holds. Review must resolve the
contradiction before release authority is introduced.

## Migration and rollback

Create or reopen the schema-1 ledger with `initialize()`, then explicitly
call `enable_account_management()`. Upgrade runs as one additive transaction.
Schema 2 adds profile and lease history, an index for original broker
observations and a set of signal keys consumed by schema 1. Existing intents,
outbox rows and balances remain in place. The upgrade retains the old fence
as the lower bound, quarantines previously cleared ACKs without qualifying
confirmation and requires explicit profile enrollment before new risk.
A schema-1 signal already consumed by an account cannot allocate again after
upgrade. Phase 6's manager entry point requires schema 2.

Stop all writers and retain a clean, closed pre-upgrade copy for evidence.
A Phase 5 executable cannot use a schema-2 file. There is no in-place
downgrade. If schema 2 has accepted any writes, retain it and reconcile those
records and exposures before considering a separate migration. Starting
an older writable copy would lose intervening holds and is unsupported.
Report uncertainty before retrying and use the original request to check
durable outcomes. The ledger remains a local SQLite candidate with the
existing rollback journal, EXTRA synchronization and offline controls.

Phase 6 uses original synthetic fixtures. Migration defects D06, D07, D10,
D12 and D15 supplied regression criteria. Verified live policies and
financial provenance, actual margin and fill repricing, release on verified
position closure, persistent Guardian and protective authority, broker
reconciliation and filesystem failure recovery remain separate gates.
[Legacy findings](../migration/05_verified_defect_register.md)

## Local synthetic benchmark

Reproduce the matrix on the installed candidate wheel using the verified
offline test environment.

```powershell
rtk proxy .foundation/final-p6/Scripts/python.exe -I -B tests/unit/test_multi_account.py --benchmark
```

The run used Windows 11 build 26300 on an Intel Core i5-9300H, four cores and
eight logical processors, CPython 3.14.11 and SQLite 3.55.0. It covered 64
scenarios and 3,696 submissions. Each scenario used a new database on the
local temporary volume, two distinct signals per account, example risk of
10 per reservation, and ample account and portfolio headroom. Enrollment
and post-run exact balance checks were outside the measured interval.
Normal submissions were paced at 10 ms. Burst submissions were offered as
quickly as the caller could enqueue them. The finite test producer uses 16
worker threads. Concurrent mode uses one connection per reservation.
Serialized mode admits eight waiting jobs plus its active writer. Both
modes used a 500 ms SQLite busy timeout, identical durability settings and
zero retries.

Latencies and queue waits report p50/p95/p99/max in milliseconds using
nearest rank. Call latency and queue wait include busy calls. Commit latency
covers successful calls only. Queue wait measures producer scheduling plus
time in the serialized reservation queue when used. The remaining call time
includes storage lock waits. CPU seconds are whole-process time during the
workload. DB bytes are the final database file size and exclude journal
peaks. One run per scenario and the small tail samples limit comparisons.
The numbers measure a local synthetic workload. Production SLOs and final
storage selection remain gated.

At 100 accounts sharing one portfolio, the concurrent burst committed 151
of 200 requests with 49 busy returns and a committed-call p99 of
3032.307 ms. The bounded writer committed 9 with 191 busy returns
and a committed-call p99 of 200.456 ms. At normal pacing the same
writers committed 160 and 149, respectively. The serialized burst
shed most offered work, which materially affects its latency percentiles.

| Accounts | Portfolios | Traffic | Writer | Commit | Busy | Deny | Unknown | Conflict | Replay | Call ms | Commit ms | Queue ms | Calls/s | Commits/s | CPU s | DB bytes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | shared | normal | concurrent | 2 | 0 | 0 | 0 | 0 | 0 | 31.958/40.643/40.643/40.643 | 31.958/40.643/40.643/40.643 | 0.526/1.433/1.433/1.433 | 31.373 | 31.373 | 0.0312 | 118784 |
| 1 | shared | normal | serialized | 2 | 0 | 0 | 0 | 0 | 0 | 23.776/23.803/23.803/23.803 | 23.776/23.803/23.803/23.803 | 0.488/6.836/6.836/6.836 | 49.915 | 49.915 | 0.0156 | 118784 |
| 1 | shared | burst | concurrent | 2 | 0 | 0 | 0 | 0 | 0 | 26.26/49.488/49.488/49.488 | 26.26/49.488/49.488/49.488 | 0.484/0.523/0.523/0.523 | 37.389 | 37.389 | 0.0469 | 118784 |
| 1 | shared | burst | serialized | 2 | 0 | 0 | 0 | 0 | 0 | 23.78/32.455/32.455/32.455 | 23.78/32.455/32.455/32.455 | 0.526/17.734/17.734/17.734 | 52.257 | 52.257 | 0.0312 | 118784 |
| 1 | independent | normal | concurrent | 2 | 0 | 0 | 0 | 0 | 0 | 37.159/48.816/48.816/48.816 | 37.159/48.816/48.816/48.816 | 0.487/0.52/0.52/0.52 | 31.567 | 31.567 | 0.0469 | 118784 |
| 1 | independent | normal | serialized | 2 | 0 | 0 | 0 | 0 | 0 | 22.464/24.491/24.491/24.491 | 22.464/24.491/24.491/24.491 | 0.469/6.39/6.39/6.39 | 49.643 | 49.643 | 0.0312 | 118784 |
| 1 | independent | burst | concurrent | 2 | 0 | 0 | 0 | 0 | 0 | 13.348/29.402/29.402/29.402 | 13.348/29.402/29.402/29.402 | 0.444/0.448/0.448/0.448 | 66.906 | 66.906 | 0.0469 | 118784 |
| 1 | independent | burst | serialized | 2 | 0 | 0 | 0 | 0 | 0 | 17.75/31.831/31.831/31.831 | 17.75/31.831/31.831/31.831 | 0.693/15.528/15.528/15.528 | 59.419 | 59.419 | 0.0312 | 118784 |
| 5 | shared | normal | concurrent | 10 | 0 | 0 | 0 | 0 | 0 | 41.834/203.958/203.958/203.958 | 41.834/203.958/203.958/203.958 | 0.451/0.622/0.622/0.622 | 43.328 | 43.328 | 0.1406 | 229376 |
| 5 | shared | normal | serialized | 10 | 0 | 0 | 0 | 0 | 0 | 42.554/62.572/62.572/62.572 | 42.554/62.572/62.572/62.572 | 22.274/48.871/48.871/48.871 | 57.047 | 57.047 | 0.1094 | 229376 |
| 5 | shared | burst | concurrent | 10 | 0 | 0 | 0 | 0 | 0 | 94.017/268.04/268.04/268.04 | 94.017/268.04/268.04/268.04 | 0.475/0.738/0.738/0.738 | 34.52 | 34.52 | 0.1406 | 229376 |
| 5 | shared | burst | serialized | 9 | 1 | 0 | 0 | 0 | 0 | 63.405/135.26/135.26/135.26 | 80.712/135.26/135.26/135.26 | 45.934/120.457/120.457/120.457 | 70.011 | 63.009 | 0.1406 | 217088 |
| 5 | independent | normal | concurrent | 10 | 0 | 0 | 0 | 0 | 0 | 44.201/95.132/95.132/95.132 | 44.201/95.132/95.132/95.132 | 0.152/0.578/0.578/0.578 | 52.59 | 52.59 | 0.2031 | 229376 |
| 5 | independent | normal | serialized | 10 | 0 | 0 | 0 | 0 | 0 | 50.315/86.847/86.847/86.847 | 50.315/86.847/86.847/86.847 | 26.506/71.213/71.213/71.213 | 53.128 | 53.128 | 0.1562 | 229376 |
| 5 | independent | burst | concurrent | 10 | 0 | 0 | 0 | 0 | 0 | 105.979/202.429/202.429/202.429 | 105.979/202.429/202.429/202.429 | 0.461/0.687/0.687/0.687 | 46.378 | 46.378 | 0.125 | 229376 |
| 5 | independent | burst | serialized | 9 | 1 | 0 | 0 | 0 | 0 | 63.263/141.323/141.323/141.323 | 83.051/141.323/141.323/141.323 | 46.398/125.103/125.103/125.103 | 67.114 | 60.403 | 0.1406 | 217088 |
| 8 | shared | normal | concurrent | 16 | 0 | 0 | 0 | 0 | 0 | 43.477/255.907/255.907/255.907 | 43.477/255.907/255.907/255.907 | 0.149/0.632/0.632/0.632 | 49.907 | 49.907 | 0.375 | 315392 |
| 8 | shared | normal | serialized | 16 | 0 | 0 | 0 | 0 | 0 | 50.054/76.889/76.889/76.889 | 50.054/76.889/76.889/76.889 | 34.555/61.106/61.106/61.106 | 65.22 | 65.22 | 0.25 | 315392 |
| 8 | shared | burst | concurrent | 15 | 1 | 0 | 0 | 0 | 0 | 156.537/638.515/638.515/638.515 | 156.537/638.321/638.321/638.321 | 0.464/0.964/0.964/0.964 | 24.291 | 22.773 | 0.2344 | 303104 |
| 8 | shared | burst | serialized | 9 | 7 | 0 | 0 | 0 | 0 | 20.163/149.578/149.578/149.578 | 86.325/149.578/149.578/149.578 | 0.427/132.484/132.484/132.484 | 101.333 | 57 | 0.1719 | 233472 |
| 8 | independent | normal | concurrent | 16 | 0 | 0 | 0 | 0 | 0 | 41.644/270.268/270.268/270.268 | 41.644/270.268/270.268/270.268 | 0.414/1.021/1.021/1.021 | 45.478 | 45.478 | 0.2656 | 315392 |
| 8 | independent | normal | serialized | 16 | 0 | 0 | 0 | 0 | 0 | 46.112/115.14/115.14/115.14 | 46.112/115.14/115.14/115.14 | 27.964/94.873/94.873/94.873 | 55.864 | 55.864 | 0.2812 | 315392 |
| 8 | independent | burst | concurrent | 16 | 0 | 0 | 0 | 0 | 0 | 111.323/323.968/323.968/323.968 | 111.323/323.968/323.968/323.968 | 0.702/17.384/17.384/17.384 | 40.946 | 40.946 | 0.3125 | 315392 |
| 8 | independent | burst | serialized | 9 | 7 | 0 | 0 | 0 | 0 | 34.772/163.51/163.51/163.51 | 94.913/163.51/163.51/163.51 | 1.989/143.038/143.038/143.038 | 84.311 | 47.425 | 0.1875 | 233472 |
| 10 | shared | normal | concurrent | 20 | 0 | 0 | 0 | 0 | 0 | 42.117/193.782/211.368/211.368 | 42.117/193.782/211.368/211.368 | 0.154/0.505/0.535/0.535 | 56.374 | 56.374 | 0.3125 | 364544 |
| 10 | shared | normal | serialized | 20 | 0 | 0 | 0 | 0 | 0 | 45.182/93.632/94.103/94.103 | 45.182/93.632/94.103/94.103 | 29.164/77.97/79.927/79.927 | 65.386 | 65.386 | 0.2656 | 364544 |
| 10 | shared | burst | concurrent | 20 | 0 | 0 | 0 | 0 | 0 | 186.226/571.899/668.634/668.634 | 186.226/571.899/668.634/668.634 | 2.14/9.136/19.507/19.507 | 28.247 | 28.247 | 0.3125 | 364544 |
| 10 | shared | burst | serialized | 9 | 11 | 0 | 0 | 0 | 0 | 0.542/136.659/150.679/150.679 | 85.688/150.679/150.679/150.679 | 0.469/118.601/134.583/134.583 | 125.979 | 56.691 | 0.1562 | 237568 |
| 10 | independent | normal | concurrent | 20 | 0 | 0 | 0 | 0 | 0 | 50.651/305.861/320.119/320.119 | 50.651/305.861/320.119/320.119 | 0.144/0.787/0.819/0.819 | 45.718 | 45.718 | 0.4062 | 364544 |
| 10 | independent | normal | serialized | 19 | 1 | 0 | 0 | 0 | 0 | 108.753/191.283/195.684/195.684 | 119.791/195.684/195.684/195.684 | 83.063/169.868/171.086/171.086 | 47.478 | 45.104 | 0.3438 | 356352 |
| 10 | independent | burst | concurrent | 20 | 0 | 0 | 0 | 0 | 0 | 187.243/487.875/601.71/601.71 | 187.243/487.875/601.71/601.71 | 0.722/53.759/71.732/71.732 | 32.933 | 32.933 | 0.5156 | 364544 |
| 10 | independent | burst | serialized | 9 | 11 | 0 | 0 | 0 | 0 | 0.477/163.061/182.667/182.667 | 103.322/182.667/182.667/182.667 | 0.432/139.433/161.565/161.565 | 105.154 | 47.319 | 0.1719 | 237568 |
| 25 | shared | normal | concurrent | 47 | 3 | 0 | 0 | 0 | 0 | 133.64/720.572/731.705/731.705 | 106.151/717.561/731.705/731.705 | 0.559/140.769/154.531/154.531 | 48.053 | 45.17 | 0.9531 | 737280 |
| 25 | shared | normal | serialized | 34 | 16 | 0 | 0 | 0 | 0 | 87.422/204.394/208.021/208.021 | 170.325/205.918/208.021/208.021 | 63.391/180.972/182.953/182.953 | 70.231 | 47.757 | 0.6719 | 585728 |
| 25 | shared | burst | concurrent | 42 | 8 | 0 | 0 | 0 | 0 | 398.001/684.224/763.633/763.633 | 322.095/677.638/763.633/763.633 | 129.9/511.531/543.206/543.206 | 60.245 | 50.606 | 0.8125 | 675840 |
| 25 | shared | burst | serialized | 9 | 41 | 0 | 0 | 0 | 0 | 0.485/127.43/163.847/163.847 | 95.099/163.847/163.847/163.847 | 0.44/109.196/142.456/142.456 | 287.286 | 51.712 | 0.1719 | 270336 |
| 25 | independent | normal | concurrent | 46 | 4 | 0 | 0 | 0 | 0 | 104.169/679.275/713.458/713.458 | 97.785/663.685/713.458/713.458 | 0.601/89.346/97.857/97.857 | 52.855 | 48.627 | 0.9219 | 724992 |
| 25 | independent | normal | serialized | 37 | 13 | 0 | 0 | 0 | 0 | 113.747/168.258/173.317/173.317 | 148.784/171.333/173.317/173.317 | 89.362/148.385/150.837/150.837 | 72.374 | 53.557 | 0.6094 | 622592 |
| 25 | independent | burst | concurrent | 40 | 10 | 0 | 0 | 0 | 0 | 414.331/704.925/800.057/800.057 | 326.754/686.815/800.057/800.057 | 154.73/536.296/568.604/568.604 | 58.247 | 46.597 | 0.75 | 655360 |
| 25 | independent | burst | serialized | 9 | 41 | 0 | 0 | 0 | 0 | 0.613/151.04/191.698/191.698 | 107.696/191.698/191.698/191.698 | 0.567/124.848/169.554/169.554 | 250.352 | 45.063 | 0.1719 | 270336 |
| 32 | shared | normal | concurrent | 55 | 9 | 0 | 0 | 0 | 0 | 120.161/679.1/691.717/691.717 | 102.93/646.164/679.1/679.1 | 0.657/119.453/126.674/126.674 | 59.08 | 50.772 | 0.9688 | 843776 |
| 32 | shared | normal | serialized | 46 | 18 | 0 | 0 | 0 | 0 | 122.503/167.373/170.195/170.195 | 153.767/168.149/170.195/170.195 | 103.627/146.256/148.757/148.757 | 74.502 | 53.548 | 0.7812 | 737280 |
| 32 | shared | burst | concurrent | 51 | 13 | 0 | 0 | 0 | 0 | 575.139/942.915/1154.686/1154.686 | 468.558/990.611/1154.686/1154.686 | 286.487/710.902/719.156/719.156 | 52.929 | 42.177 | 1.0625 | 794624 |
| 32 | shared | burst | serialized | 9 | 55 | 0 | 0 | 0 | 0 | 1.153/115.49/166.338/166.338 | 95.855/166.338/166.338/166.338 | 1.117/93.407/147.221/147.221 | 367.658 | 51.702 | 0.1562 | 282624 |
| 32 | independent | normal | concurrent | 53 | 11 | 0 | 0 | 0 | 0 | 110.614/670.763/706.755/706.755 | 93.426/480.877/520.426/520.426 | 0.603/88.452/98.961/98.961 | 55.818 | 46.224 | 1.0938 | 819200 |
| 32 | independent | normal | serialized | 45 | 19 | 0 | 0 | 0 | 0 | 99.955/177.725/188.885/188.885 | 155.789/179.377/188.885/188.885 | 72.953/157.014/165.661/165.661 | 76.283 | 53.636 | 0.7188 | 724992 |
| 32 | independent | burst | concurrent | 51 | 13 | 0 | 0 | 0 | 0 | 537.571/947.896/1202.642/1202.642 | 430.204/1001.615/1202.642/1202.642 | 259.088/653.422/662.239/662.239 | 51.265 | 40.852 | 0.9688 | 794624 |
| 32 | independent | burst | serialized | 9 | 55 | 0 | 0 | 0 | 0 | 0.714/113.984/162.899/162.899 | 93.553/162.899/162.899/162.899 | 0.678/90.671/147.455/147.455 | 375.168 | 52.758 | 0.0781 | 282624 |
| 50 | shared | normal | concurrent | 80 | 20 | 0 | 0 | 0 | 0 | 229.403/787.974/815.618/817.679 | 170.158/638.29/817.679/817.679 | 118.722/267.042/284.767/287.163 | 60.928 | 48.743 | 1.5625 | 1196032 |
| 50 | shared | normal | serialized | 70 | 30 | 0 | 0 | 0 | 0 | 128.194/166.68/172.403/174.701 | 144.841/169.096/174.701/174.701 | 109.318/144.388/149.101/156.345 | 82.089 | 57.462 | 1 | 1081344 |
| 50 | shared | burst | concurrent | 84 | 16 | 0 | 0 | 0 | 0 | 679.754/1355.107/1439.169/1522.314 | 679.754/1370.896/1522.314/1522.314 | 531.897/1129.854/1191.777/1214.773 | 63.653 | 53.468 | 1.4375 | 1253376 |
| 50 | shared | burst | serialized | 9 | 91 | 0 | 0 | 0 | 0 | 1.141/75.664/139.132/153.129 | 91.903/153.129/153.129/153.129 | 1.126/56.23/120.328/136.77 | 615.767 | 55.419 | 0.1562 | 327680 |
| 50 | independent | normal | concurrent | 81 | 19 | 0 | 0 | 0 | 0 | 239.926/853.471/870.436/884.744 | 187.747/805.556/884.744/884.744 | 112.037/274.881/310.358/319.091 | 59.03 | 47.814 | 1.5625 | 1208320 |
| 50 | independent | normal | serialized | 80 | 20 | 0 | 0 | 0 | 0 | 116.6/165.723/189.128/194.789 | 129.873/166.138/194.789/194.789 | 99.261/143.464/165.345/166.002 | 79.516 | 63.613 | 1.0625 | 1196032 |
| 50 | independent | burst | concurrent | 83 | 17 | 0 | 0 | 0 | 0 | 663.913/1288.335/1315.598/1332.657 | 620.967/1230.63/1332.657/1332.657 | 497.929/1031.322/1090.944/1104.355 | 72.359 | 60.058 | 1.2656 | 1232896 |
| 50 | independent | burst | serialized | 9 | 91 | 0 | 0 | 0 | 0 | 0.825/100.98/188.685/211.285 | 126.988/211.285/211.285/211.285 | 0.782/72.664/164.257/185.643 | 452.023 | 40.682 | 0.2188 | 327680 |
| 100 | shared | normal | concurrent | 160 | 40 | 0 | 0 | 0 | 0 | 354.14/915.384/1007.301/1050.775 | 269.306/847.704/1007.298/1050.775 | 178.062/373.566/411.314/415.372 | 66.55 | 53.24 | 2.875 | 2310144 |
| 100 | shared | normal | serialized | 149 | 51 | 0 | 0 | 0 | 0 | 126.921/149.7/153.645/157.391 | 133.701/150.336/157.318/157.391 | 110.291/130.69/136.769/138.471 | 86.367 | 64.343 | 2.1406 | 2170880 |
| 100 | shared | burst | concurrent | 151 | 49 | 0 | 0 | 0 | 0 | 1539.241/2859.64/2985.889/3105.172 | 1559.961/2885.433/3032.307/3105.172 | 1404.897/2678.644/2782.181/2786.397 | 63.048 | 47.601 | 3.2812 | 2195456 |
| 100 | shared | burst | serialized | 9 | 191 | 0 | 0 | 0 | 0 | 9.684/14.972/163.669/200.456 | 129.869/200.456/200.456/200.456 | 9.647/14.754/144.008/178.826 | 948.409 | 42.678 | 0.2344 | 458752 |
| 100 | independent | normal | concurrent | 155 | 45 | 0 | 0 | 0 | 0 | 478.195/1117.714/1283.672/1340.798 | 371.145/1040.366/1304.704/1340.798 | 299.866/642.025/718.191/725.95 | 60.146 | 46.613 | 3.3438 | 2252800 |
| 100 | independent | normal | serialized | 126 | 74 | 0 | 0 | 0 | 0 | 139.835/180.435/217.036/222.655 | 159.478/206.556/221.649/222.655 | 122.796/157.542/195.056/198.584 | 85.535 | 53.887 | 1.9688 | 1888256 |
| 100 | independent | burst | concurrent | 154 | 46 | 0 | 0 | 0 | 0 | 1427.399/2719.679/2837.558/2971.014 | 1427.399/2755.37/2871.527/2971.014 | 1242.864/2522.231/2645.144/2662.173 | 65.997 | 50.817 | 3.2188 | 2228224 |
| 100 | independent | burst | serialized | 9 | 191 | 0 | 0 | 0 | 0 | 2.274/5.13/129.323/163.578 | 101.414/163.578/163.578/163.578 | 2.259/5.011/113.265/146.379 | 1156.81 | 52.056 | 0.1562 | 458752 |
