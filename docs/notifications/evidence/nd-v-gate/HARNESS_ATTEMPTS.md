# Harness accounting

These attempts do not establish provider qualification:

1. Initial nested PowerShell launch lost the PYTHONPATH assignment and pytest
   failed to import `trishul` during conftest loading. No product tests ran.
   The Python runner now sets its child environment directly.
2. `harness-initial-setup-failure.txt`: 7 failures, 12 setup errors, 2 warnings.
   The global socket connect guard also intercepted Windows asyncio's internal
   wake socket. It was removed; both provider socket factories and DNS remain
   synthetic. No external delivery occurred.
3. `harness-initial-contract-failure.txt`: 19 failures, including incomplete
   fixture contracts. Required schema/correlation/causation fields and strict
   enum values were corrected.
4. Two subsequent debugging runs exposed a missing synthetic `setsockopt`
   method. One showed 18 failures and 1 passing control in terminal output;
   neither exited normally because failed fixture setup left SQLite threads
   open. Both task-owned sessions were interrupted. These are excluded from
   acceptance counts. Setup now closes its manager on barrier failure.
5. `failing-before-5e7c717.txt` is the first cleanly completed behavioral run:
   **17 failed, 2 passed, zero setup errors**. Both native transport controls
   pass. Failures occur at the intended safety assertions or corresponding
   provider errors. Application source is unchanged from `5e7c717`.
6. `pytest-application-initial-import-failure.txt`: collection failed because
   frozen research modules were absent from PYTHONPATH. The corrected source
   run includes this worktree's `research/backtesting`, and is recorded in
   `pytest-application.txt`. No dependency was installed or changed.

No skipped/xfail marker hides the unresolved safety assertions. No passing-after
remediation run exists: implementation stopped at the ND-V09 decision gate.
