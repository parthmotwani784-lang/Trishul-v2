"""V6 — Night Backtester integration readiness (typed interface only).

VISHNU depends on this protocol, not on the Night Backtester module. No
modifications to Night Backtester's worktree, branch, scheduler, compute
providers, persistence, checkpoints or research memory. VISHNU works
independently of Night Backtester and Kaggle.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class NightBacktesterRequest:
    """Typed research request VISHNU can hand to Night Backtester."""

    job_id: str
    dataset_manifest_hash: str
    strategy_digests: tuple[str, ...]
    config: dict[str, Any]
    seed: int = 0
    partition: str = "research"


@dataclass(frozen=True)
class NightBacktesterResult:
    """Typed result handover from Night Backtester to VISHNU."""

    job_id: str
    candidate_id: str
    state: str
    evidence_digest: str | None
    rejection_reason: str | None
    compute_seconds: float


@runtime_checkable
class NightBacktesterPort(Protocol):
    """Interface Night Backtester implements; VISHNU references it only."""

    def request_qualification(self, request: NightBacktesterRequest) -> str: ...
    def hand_over_results(self, job_id: str) -> tuple[NightBacktesterResult, ...]: ...


def make_synthetic_night_backtester_request(
    *, job_id: str = "vishnu-nb-synthetic-001", dataset_manifest_hash: str = "0" * 64
) -> NightBacktesterRequest:
    """Synthetic fixture for offline testing; no Night Backtester involved."""
    return NightBacktesterRequest(
        job_id=job_id,
        dataset_manifest_hash=dataset_manifest_hash,
        strategy_digests=(),
        config={},
    )


class UnavailableNightBacktester:
    """Explicitly unavailable Night Backtester dependency.

    VISHNU operates without Night Backtester; this surface remains
    explicitly unavailable until a separate integration gate approves it.
    """

    def request_qualification(self, request: NightBacktesterRequest) -> str:
        raise RuntimeError("Night Backtester integration is not authorized")

    def hand_over_results(self, job_id: str) -> tuple[NightBacktesterResult, ...]:
        raise RuntimeError("Night Backtester integration is not authorized")
