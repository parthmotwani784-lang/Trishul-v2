"""VISHNU strategy research read source. Read-only observer; never initiates research."""

from __future__ import annotations

from datetime import datetime

from trishul.contracts.identity import StrategyIdentity
from trishul.contracts.policy_integration import StrategyProfile

from ..models import (
    DashboardSnapshot,
    ExecutionView,
    Health,
    ModuleView,
    PerformanceView,
    StrategyView,
)

MAX_STRATEGIES = 200


class VishnuSource:
    """VISHNU strategy research read source.

    Projects strategy registry and research evidence into a DashboardSnapshot
    fragment. Does not initiate strategy research.
    """

    def __init__(
        self,
        *,
        profiles: tuple[StrategyProfile, ...] = (),
        identities: tuple[StrategyIdentity, ...] = (),
    ) -> None:
        self._profiles = profiles[:MAX_STRATEGIES]
        self._identities = identities[:MAX_STRATEGIES]

    def read_snapshot(self, at: datetime) -> DashboardSnapshot:
        from trishul.contracts.types import utc_datetime

        at = utc_datetime(at)

        if not self._profiles:
            return DashboardSnapshot(
                generated_at=at,
                modules=(
                    ModuleView(
                        name="VISHNU",
                        health="unavailable",
                        as_of=None,
                        detail="No strategy registry connected",
                        provenance="unavailable",
                    ),
                ),
                execution=ExecutionView(status="unavailable", provenance="unavailable"),
                performance=PerformanceView(as_of=at, provenance="unavailable"),
            )

        strategies: list[StrategyView] = []
        for profile in self._profiles:
            strategies.append(
                StrategyView(
                    key=profile.strategy.strategy_id,
                    revision=profile.strategy.revision,
                    research_status="validating",
                    approval_status="awaiting_review",
                    screening_status="passed",
                    validation_status="pending",
                    evidence_digest=profile.strategy.artifact_digest,
                    provenance="accepted_contract",
                )
            )

        # Determine overall health from profile validity
        healthy = all(p.stress_drawdown_cash >= max(p.historical_drawdowns_cash) for p in self._profiles)
        health: Health = "healthy" if healthy else "degraded"

        return DashboardSnapshot(
            generated_at=at,
            modules=(
                ModuleView(
                    name="VISHNU",
                    health=health,
                    as_of=None,
                    detail=f"{len(strategies)} strategy(ies) in registry",
                    provenance="accepted_contract",
                ),
            ),
            strategies=tuple(strategies),
            execution=ExecutionView(status="planned", provenance="unavailable"),
            performance=PerformanceView(as_of=at, provenance="unavailable"),
        )
