# Offline PostgreSQL Guardian trial

Owner authorized this disposable experiment on 2026-12-21. It is not an
operational backend or a controlled benchmark. Do not point it at an existing
database. The P7.6 fixture worktree must be clean at
`e3514c79cfa668af520a775876745d43460fc594`.

## Installed materials and settings

The local trial root is the ignored
`C:\Users\motwa\Downloads\TradingProjects\TRISHUL-p77-performance\.foundation\p77-postgres-offline`.
`server\pgsql\bin` contains PostgreSQL 18.7 Windows x64, extracted only after
checking the 389,515,503-byte EDB archive against SHA-256
`ead0bbc27fb678fa24dcf86b738981323042abd073c744103bf7f3aed23f9a33`.
The source was `https://get.enterprisedb.com/postgresql/postgresql-18.7-1-windows-x64-binaries.zip`.
The SHA-256 of `postgres.exe`, `pg_ctl.exe`, `initdb.exe` and `psql.exe` is,
respectively, `4e67c961ac182a36c44a18fefcb5548d1ad5b40b252abb9cfa1259112d7faf75`,
`5083fb9353a569ab00cefb8bee79f2e9b98b96ae527fdae2fb30a2737d11aff4`,
`1bb6b320887e52e45d1cdf0e7db57aded35854992cabc31bdba525f774708483`, and
`3b1dc3f517736ea9ecfc0a5609269e8d5661e98262c1f88e0d65d99175dc4b57`.

`driver` is a separate `uv pip --target` installation of the two verified
PyPI wheels, with no dependencies installed into the project environment:

- `psycopg-3.3.10-py3-none-any.whl`: `a0c6910e905c0bf28ece8a5c6374ecacdb21c32938dc376090add4b59b433440`.
- `psycopg_binary-3.3.10-cp314-cp314-win_amd64.whl`: `9440af15b23eda26c93a1f0021c8a4c0cb3f79e0163080ec2453bb4b9622958f`.

The trial reported binary Psycopg 3.3.10 and libpq 18.4 with the pinned
CPython 3.14.11. The server is initialized with per-attempt synthetic randomly
generated roles, SCRAM authentication, `127.0.0.1` only and a dynamically
chosen port. It uses 32 MiB shared buffers, 32 connections, 128 MiB max WAL,
3 s statement and 1 s lock timeouts, fsync, synchronous commits and full-page
writes. The trial script uses immediate shutdown to exercise recovery; it
creates a fresh scratch directory and stops in `finally`. Its role passwords
are not printed or committed. `log_statement=none` does not guarantee that
server error logs cannot contain SQL; inspect logs before sharing them.

One point sample during the test suite showed seven server processes totaling
93,089,792 bytes working set and 1.046875 CPU seconds since their starts;
shared pages may be counted more than once. It is neither a peak nor a resource
qualification. No server was running after the test suite and standalone run.

## Reproduce bounded correctness

From the PR worktree, use the existing Python 3.14.11 environment. This
command creates and stops a new cluster, copies synthetic fixtures, and emits
raw output; its timing is diagnostic, not controlled:

```powershell
$env:PYTHONPATH = 'src'
$py = 'C:/Users/motwa/Downloads/TradingProjects/TRISHUL-consolidated-offline/.venv/Scripts/python.exe'
& $py -s -B scripts/trial_guardian_postgres.py `
  --bin .foundation/p77-postgres-offline/server/pgsql/bin `
  --driver .foundation/p77-postgres-offline/driver `
  --scratch .foundation/p77-postgres-offline/NEW-UNUSED-DIRECTORY `
  --accounts 1 5 --repetitions 1 --matched-correctness `
  --fixture-root C:/Users/motwa/Downloads/TradingProjects/TRISHUL-V2/.foundation/p76-delivery
```

For the opt-in pytest cases set `TRISHUL_P77_PG_BIN` to the absolute `bin`
directory, `TRISHUL_P77_PG_DRIVER` to the absolute `driver` directory,
`TRISHUL_P77_FIXTURE_ROOT` to the pinned fixture worktree, and `PYTHONPATH` to
`src`; run `python -B -m pytest -p pytest_asyncio.plugin
tests/integration/test_p77_postgres_trial.py`. Without explicit server and
driver paths the optional tests skip. A `--basetemp` under the ignored trial
root retains server logs and failed attempts. Use a fresh path for each run.

The controller starts with `pg_ctl -D <new-scratch>\cluster -l
<new-scratch>\server.log -w -t 25 start` and stops with `pg_ctl -D
<new-scratch>\cluster -w -t 25 -m immediate stop`. If interrupted, check the
specific cluster's `postmaster.pid`, then use that exact stop command; never
stop other PostgreSQL processes. Credentials remain local to the attempt.

After confirming that every trial cluster has stopped and desired evidence has
been retained, the owner may remove the verified absolute trial root with
PowerShell `Remove-Item -LiteralPath <verified-trial-root> -Recurse`; never
target an existing database or another worktree. Preserve logs before cleanup.

## Evidence and next gate

`matched-run-01.jsonl` SHA-256 before UTF-16-to-UTF-8 normalization was
`a1fddfa895fffc8ce686503cd0f8a0158e09ff52e8584c638d2f4df2a611a26f`;
the retained UTF-8 copy hashes to
`d8602489188355191ba777dd0000d5dd157307bcc727ee3efaace103bc5b1df1`.
The attempt's stderr was empty; server log SHA-256 was
`b5809e311d49c10269745c51eb161bd652fe1e661f42badf039f259f8b057eee`.
The first failed smoke attempt and test attempts remain under the trial root.
The opt-in suite passed 11 tests, and the standalone run's paired input
digests matched. Read the feasibility report for exact coverage and limitations.

The subsequent ten-account follow-up and its process-tree sampling command are
documented in [the follow-up report](postgres-ten-account/REPORT.md). The
optional `scripts/measure_p77_postgres.ps1` samples an explicitly supplied
client PID and the exact trial server executable into a new JSONL file. For a
local PowerShell execution policy that blocks scripts, invoke this specific
script with `powershell -NoProfile -ExecutionPolicy Bypass -File` for the
monitor process only; no machine-wide execution policy is changed. The earlier
instruction below remains a controlled-runner readiness gate, not a claim that
the current non-isolated diagnostic qualifies performance.

Before any controlled comparison, complete equivalent multi-account proof and
liability assertions, actual client-process crash tests around Guardian COMMIT,
resource telemetry, repeatability and the matched 10-account cases. Then pin
clean source and fixture, collect per-offer and protection outcomes without
dropping refusals, and obtain a new owner-confirmed isolated window. Do not
interpret the current runner's elapsed fields as acceptance evidence.
