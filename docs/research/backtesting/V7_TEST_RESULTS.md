# V7 focused verification record

Existing pinned Python runtime: 3.14.11. Synthetic tests used one worker, no historical scans, benchmarks, broker access or dependency installation.

Commands from the isolated research worktree, with `PYTHONPATH=src;research/backtesting` and pytest plugin autoload disabled:

- `python -B -m pytest -q -p no:cacheprovider research/backtesting/test_v7.py` — 10 passed after the final focused additions.
- `python -B -m pytest -q -p no:cacheprovider research/backtesting` — final serial selection **49 passed in 2.19 seconds** after the alignment assertion.
- `python -B -m ruff check research/backtesting` — passed after import cleanup.
- `git diff --check` — passed; Git reported only working-copy line-ending normalization warnings.
- `python -B research/backtesting/workflow_v6.py` — completed with two distinct candidate histories, complete-trade screening, marked equity/drawdown and open liability.

The previous V6 suite recorded 39 passed; the new V7 file adds 10 focused tests. These counts are test executions, not production acceptance. A passing synthetic regression does not prove durable recovery, authenticated feedback or broker parity.
