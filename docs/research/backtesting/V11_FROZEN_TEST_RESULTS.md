# V11 final correction — synthetic test execution

Environment: isolated local research worktree; pinned CPython 3.14.11; one test worker; synthetic fixtures only; pytest plugin autoload disabled. No historical archive, broker, Kaggle or benchmark workload was accessed.

| Check | Actual command scope | Outcome |
| --- | --- | --- |
| Focused validation/interface regression | `python -B -m pytest -q -p no:cacheprovider research/backtesting/test_v11_freeze.py research/backtesting/test_v11_final.py research/backtesting/test_v9_runtime.py research/backtesting/test_v10_defects.py` | 27 passed in 1.70 seconds. |
| Final research regression | `python -B -m pytest -q -p no:cacheprovider research/backtesting` | 187 passed in 7.56 seconds. |
| Static lint | `python -B -m ruff check research/backtesting` | All checks passed. |
| Patch whitespace | `git diff --check` | Passed; only Windows LF-to-CRLF notices. |

Focused tests exercise candidate-specific M5 source selection in walk-forward and sensitivity replay; absolute `decision_start` bounds and feature-only warm-up; versioned JSON job and result records; exact tagged Fraction/Decimal values; source/dataset mismatch rejection; and explicit warm-up, replay-budget and insufficient-validation-trade deferrals. The complete suite checks prior V1–V11 research behavior. These are fixture results and do not establish real-market accuracy, capacity or production readiness.
