"""V6 — Shared research configuration.

Editable research configuration only. Distinct from observed runtime progress,
immutable qualification evidence and trusted approval decisions. No dashboard
server, notification provider or credential store is implemented here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class ResearchConfig:
    """Editable VISHNU research configuration.

    Arbitrary dashboard settings must not override authoritative research and
    safety controls. All numeric bounds are explicit and owner-approved.
    """

    # Dataset selection
    dataset_version: str
    instrument: str
    timeframe: str
    partition: str = "research"

    # Strategy and feature selection
    strategy_name: str = "synthetic"
    feature_names: tuple[str, ...] = ("sma", "rsi")
    feature_periods: tuple[int, ...] = (14, 14)

    # Parameter search ranges
    parameter_grid: dict[str, tuple[Any, ...]] = field(default_factory=dict)

    # Candidate and resource limits
    max_candidates: int = 32
    max_replays: int = 8
    max_concurrent_jobs: int = 1
    max_seconds_per_job: int = 3600
    max_rows: int = 10_000

    # Training / validation / out-of-sample windows
    train_window: int = 30
    test_window: int = 15
    step: int = 5
    purge: int = 0
    decision_start: int = 0

    # Walk-forward settings
    walk_forward_folds: int = 8
    minimum_complete_trades: int = 1

    # Cost and slippage assumptions (owner-approved configuration, not universal)
    spread: str = "0.0001"
    max_fill: str = "0.01"
    commission_per_lot: str = "0"
    slippage: str = "0"

    # Validation and robustness policy
    validation_policy: str = "walk_forward"
    robustness_policy: str = "sensitivity_and_cost_stress"

    # Rule compatibility scope
    rule_version: str | None = None
    account_scope: tuple[int, ...] = ()
    max_drawdown_risk: str = "0.04"

    # Compute provider
    compute_provider: str = "local"
    kaggle_enabled: bool = False

    # Checkpoint and resume options
    checkpoint_enabled: bool = True
    resume_allowed: bool = True

    # Notification settings (read-only contract references; no provider implemented)
    notification_enabled: bool = False

    # Artifact approval status (immutable evidence once set)
    artifact_approval_status: str = "unapproved"
    approved_at: datetime | None = None

    def __post_init__(self) -> None:
        if not 1 <= self.max_candidates <= 100000:
            raise ValueError("max_candidates must be bounded")
        if not 1 <= self.max_replays <= 32:
            raise ValueError("max_replays must be bounded")
        if not 1 <= self.max_concurrent_jobs <= 16:
            raise ValueError("max_concurrent_jobs must be bounded")
        if not 1 <= self.max_seconds_per_job <= 86400:
            raise ValueError("max_seconds_per_job must be bounded")
        if not 1 <= self.max_rows <= 10_000:
            raise ValueError("max_rows must be bounded to synthetic qualification")
        if not (
            1 <= self.train_window <= 511
            and 3 <= self.test_window <= 512
            and self.train_window + self.test_window <= 512
            and 1 <= self.step <= 32
            and 0 <= self.purge < self.train_window
            and 0 <= self.decision_start < self.max_rows
            and 1 <= self.walk_forward_folds <= 8
            and self.minimum_complete_trades >= 1
        ):
            raise ValueError("bounded chronological research windows required")
        if self.compute_provider != "local":
            raise ValueError("only local offline compute is qualified")
        for name in ("spread", "commission_per_lot", "slippage", "max_fill", "max_drawdown_risk"):
            value = Decimal(getattr(self, name))
            if not value.is_finite() or value < 0:
                raise ValueError("finite nonnegative research costs and limits required")
        if not 0 < Decimal(self.max_drawdown_risk) <= Decimal("0.04"):
            raise ValueError("governing 4% envelope cannot be loosened")
        if self.kaggle_enabled:
            raise ValueError("Kaggle is not authorized for VISHNU offline scope")


@dataclass(frozen=True)
class ObservedProgress:
    """Observed runtime progress (mutable, not evidence)."""

    jobs_started: int = 0
    jobs_completed: int = 0
    candidates_screened: int = 0
    candidates_rejected: int = 0
    last_updated: datetime | None = None


@dataclass(frozen=True)
class QualificationProjection:
    """Read-only qualification projection for dashboard display."""

    candidate_id: str
    state: str
    evidence_digest: str | None = None
    projection_note: str = "synthetic qualification does not certify live performance"
