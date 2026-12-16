"""Thin bounded research job adapter for local VISHNU or an external scheduler.

The scheduler owns lifecycle, resources and persistence. This adapter reuses the
existing screening, economic replay and validation functions without approval
or execution authority.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from economic_simulator import AccountConfig, Instrument
from pipeline_v6 import screen_composed
from scalable_screen import FeatureTape, ScreenWindow, screen_batches
from strategy_v5 import digest
from strategy_v6 import ComposedStrategy
from validation_v8 import validate_actual


@dataclass(frozen=True)
class ResearchJob:
    id: str
    window: ScreenWindow
    candidate_factory: Callable[[], Iterable[ComposedStrategy]]
    expected_candidates: int
    instrument: Instrument
    account: AccountConfig
    spread: Decimal
    max_fill: Decimal
    portfolio_limit: Decimal
    checkpoint_path: Path
    train: int
    test: int
    step: int
    higher_bars: dict[str, tuple] | None = None
    max_replays: int = 8

    def __post_init__(self):
        if (
            not self.id
            or not 1 <= self.expected_candidates <= 100000
            or not 1 <= self.max_replays <= 32
            or not 6 <= len(self.window.bars) <= 512
            or len(self.window.bars) - self.window.decision_start < 3
            or self.window.instrument != self.instrument.symbol
            or self.spread < 0
            or self.max_fill <= 0
            or self.portfolio_limit <= 0
        ):
            raise ValueError("bounded synthetic research job required")


def run_research_job(job: ResearchJob) -> Iterator[dict]:
    """Yield one candidate outcome at a time; never promote or expose holdout."""
    tape = FeatureTape(
        job.window.bars, instrument=job.window.instrument, timeframe=job.window.timeframe,
        session_gaps=job.window.session_gaps,
    )
    configuration_id = digest((
        job.id, job.instrument, job.account, job.spread, job.max_fill,
        job.portfolio_limit, job.train, job.test, job.step, job.max_replays,
        tuple(sorted((job.higher_bars or {}).items())),
    ))
    pending: deque[ComposedStrategy] = deque()

    def tracked_candidates():
        for item in job.candidate_factory():
            pending.append(item)
            yield item

    replayed = 0
    rows = screen_batches(
        tracked_candidates(), tape, checkpoint_path=job.checkpoint_path,
        plan_id=job.id, expected_candidates=job.expected_candidates,
        decision_start=job.window.decision_start, configuration_id=configuration_id,
    )
    try:
        for screen in rows:
            candidate = pending.popleft()
            if candidate.identity != screen["candidate"]:
                raise ValueError("candidate screening order mismatch")
            outcome = {"candidate": candidate.identity, "screen": screen,
                       "economic": None, "validation": None,
                       "eligibility": "rejected" if screen["status"] == "rejected"
                       else "deferred"}
            if screen["status"] == "rejected":
                yield outcome
                continue
            if replayed >= job.max_replays:
                outcome["reason"] = "economic_replay_budget"
                yield outcome
                continue
            replayed += 1
            scopes = {c.source_timeframe for c in candidate.components if c.source_timeframe}
            if not scopes <= set(job.higher_bars or {}):
                raise ValueError("missing candidate higher timeframe source")
            higher = {scope: job.higher_bars[scope] for scope in scopes}
            economic = screen_composed(
                (candidate,), job.window.bars[job.window.decision_start:],
                job.instrument, job.account, spread=job.spread, max_fill=job.max_fill,
                portfolio_limit=job.portfolio_limit, higher_bars=higher,
                warmup_bars=job.window.bars[:job.window.decision_start],
                session_gaps=job.window.session_gaps,
            )[0]
            outcome["economic"] = economic
            if economic["status"] == "rejected":
                outcome["eligibility"] = "rejected"
                yield outcome
                continue
            validation = validate_actual(
                candidate, job.window.bars, job.instrument, job.account,
                partition="research", spread=job.spread, max_fill=job.max_fill,
                portfolio_limit=job.portfolio_limit, train=job.train,
                test=job.test, step=job.step, higher_bars=higher,
                session_gaps=job.window.session_gaps,
            )
            outcome["validation"] = validation
            outcome["eligibility"] = (
                "awaiting_independent_review" if validation["eligible_for_review"]
                else "rejected"
            )
            yield outcome
    finally:
        rows.close()
