"""Thin bounded research job adapter for local VISHNU or an external scheduler.

The scheduler owns lifecycle, resources and persistence. This adapter reuses the
existing screening, economic replay and validation functions without approval
or execution authority.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from economic_simulator import AccountConfig, Instrument
from pipeline_v6 import screen_composed
from research_factory import Bar
from scalable_screen import FeatureTape, ScreenWindow, screen_batches
from strategy_v5 import digest
from strategy_v6 import ComposedStrategy
from validation_v8 import validate_actual

JOB_SCHEMA = "trishul.research.job.v1"
RESULT_SCHEMA = "trishul.research.result.v1"


def _wire(value: Any) -> Any:
    """Encode exact financial scalars as tagged JSON values."""
    if isinstance(value, Fraction):
        return {"fraction": [value.numerator, value.denominator]}
    if isinstance(value, Decimal):
        return {"decimal": str(value)}
    if isinstance(value, (tuple, list)):
        return [_wire(item) for item in value]
    if isinstance(value, dict):
        if not all(isinstance(key, str) for key in value):
            raise ValueError("research result requires string mapping keys")
        return {key: _wire(item) for key, item in value.items()}
    if value is None or type(value) in {bool, int, str}:
        return value
    raise TypeError("unsupported research result value")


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
    higher_bars: dict[str, tuple[Bar, ...]] | None = None
    max_replays: int = 8
    candidate_source_id: str = "local_vishnu"

    def __post_init__(self):
        if (
            not self.id
            or not self.candidate_source_id
            or not callable(self.candidate_factory)
            or not 1 <= self.expected_candidates <= 100000
            or not 1 <= self.max_replays <= 32
            or not 6 <= len(self.window.bars) <= 512
            or len(self.window.bars) - self.window.decision_start < 6
            or self.window.instrument != self.instrument.symbol
            or not all(value.is_finite() for value in (
                self.spread, self.max_fill, self.portfolio_limit
            ))
            or self.spread < 0
            or self.max_fill <= 0
            or self.portfolio_limit <= 0
            or not 1 <= self.train < len(self.window.bars) - self.window.decision_start
            or not 3 <= self.test <= len(self.window.bars) - self.window.decision_start - self.train
            or not 1 <= self.step <= 32
        ):
            raise ValueError("bounded synthetic research job required")

    def to_record(self) -> dict:
        """Serializable immutable plan; runtime sources are resolved by the caller."""
        tape = FeatureTape(
            self.window.bars, instrument=self.window.instrument,
            timeframe=self.window.timeframe, session_gaps=self.window.session_gaps,
        )
        return {
            "schema": JOB_SCHEMA,
            "id": self.id,
            "candidate_source_id": self.candidate_source_id,
            "expected_candidates": self.expected_candidates,
            "window": {
                "id": self.window.id,
                "instrument": self.window.instrument,
                "timeframe": self.window.timeframe,
                "bar_count": len(self.window.bars),
                "decision_start": self.window.decision_start,
                "dataset_digest": tape.dataset_digest,
            },
            "instrument_digest": digest(asdict(self.instrument)),
            "account_digest": digest(asdict(self.account)),
            "higher_stream_digests": {
                scope: digest(tuple(bar.model_dump(mode="json") for bar in rows))
                for scope, rows in sorted((self.higher_bars or {}).items())
            },
            "economics": {
                "spread": str(self.spread),
                "max_fill": str(self.max_fill),
                "portfolio_limit": str(self.portfolio_limit),
            },
            "validation": {"partition": "research", "train": self.train,
                           "test": self.test, "step": self.step},
            "max_replays": self.max_replays,
        }

    @classmethod
    def from_record(
        cls, record: dict, *, window: ScreenWindow,
        candidate_factory: Callable[[], Iterable[ComposedStrategy]],
        candidate_source_id: str,
        instrument: Instrument, account: AccountConfig, checkpoint_path: Path,
        higher_bars: dict[str, tuple[Bar, ...]] | None = None,
    ) -> ResearchJob:
        """Resolve local sources and reject any manifest/source mismatch."""
        if (
            not isinstance(record, dict)
            or record.get("schema") != JOB_SCHEMA
            or record.get("candidate_source_id") != candidate_source_id
        ):
            raise ValueError("unsupported research job contract")
        try:
            economics = record["economics"]
            validation = record["validation"]
            job = cls(
                record["id"], window, candidate_factory, record["expected_candidates"],
                instrument, account, Decimal(economics["spread"]),
                Decimal(economics["max_fill"]), Decimal(economics["portfolio_limit"]),
                checkpoint_path, validation["train"], validation["test"],
                validation["step"], higher_bars=higher_bars,
                max_replays=record["max_replays"],
                candidate_source_id=candidate_source_id,
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("invalid research job contract") from exc
        if job.to_record() != record:
            raise ValueError("research job manifest or source mismatch")
        return job


def _result(job: ResearchJob, candidate: ComposedStrategy, outcome: dict) -> dict:
    return _wire({
        "schema": RESULT_SCHEMA, "job_id": job.id,
        "candidate": candidate.identity,
        "candidate_configuration_digest": candidate.configuration_digest,
        "screen": outcome["screen"], "economic": outcome["economic"],
        "validation": outcome["validation"],
        "eligibility": outcome["eligibility"],
        "deferred_reason": outcome["deferred_reason"],
    })


def run_research_job(job: ResearchJob) -> Iterator[dict]:
    """Yield one candidate outcome at a time; never promote or expose holdout."""
    tape = FeatureTape(
        job.window.bars, instrument=job.window.instrument, timeframe=job.window.timeframe,
        session_gaps=job.window.session_gaps,
    )
    configuration_id = digest(job.to_record())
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
            outcome = {"screen": screen, "economic": None, "validation": None,
                       "eligibility": "rejected" if screen["status"] == "rejected"
                       else "deferred", "deferred_reason": None}
            if screen["status"] == "rejected":
                yield _result(job, candidate, outcome)
                continue
            if screen["status"] == "deferred" and (
                "insufficient_feature_warmup" in screen["reasons"]
            ):
                outcome["deferred_reason"] = "insufficient_feature_warmup"
                yield _result(job, candidate, outcome)
                continue
            if replayed >= job.max_replays:
                outcome["deferred_reason"] = "economic_replay_budget"
                yield _result(job, candidate, outcome)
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
                yield _result(job, candidate, outcome)
                continue
            validation = validate_actual(
                candidate, job.window.bars, job.instrument, job.account,
                partition="research", spread=job.spread, max_fill=job.max_fill,
                portfolio_limit=job.portfolio_limit, train=job.train,
                test=job.test, step=job.step, higher_bars=higher,
                session_gaps=job.window.session_gaps,
                decision_start=job.window.decision_start,
            )
            outcome["validation"] = validation
            if validation["eligible_for_review"]:
                outcome["eligibility"] = "awaiting_independent_review"
            elif validation["complete_trade_samples"] == 0:
                outcome["deferred_reason"] = "insufficient_validation_trades"
            else:
                outcome["eligibility"] = "rejected"
            yield _result(job, candidate, outcome)
    finally:
        rows.close()
