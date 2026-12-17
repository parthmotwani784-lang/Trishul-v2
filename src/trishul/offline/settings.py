"""Versioned settings for local fixture state and frozen strategy reconstruction."""

from decimal import Decimal

from pydantic import Field

from shared_features import FeatureSpec
from strategy_v6 import ComposedStrategy, feature_combinations

from ..contracts.identity import AccountIdentity
from ..contracts.policy_integration import IntegrationTrust
from ..contracts.types import Contract, Digest, Identifier, UtcTime


class StrategyBinding(Contract):
    """Exact supported V11 fixture strategy specification and expected digest."""

    alias: Identifier
    name: Identifier
    instrument: Identifier
    timeframe: str
    feature: str
    period: int
    threshold: Decimal
    stop_distance: Decimal
    take_distance: Decimal
    quantity: Decimal
    configuration: Digest

    def build(self) -> tuple[ComposedStrategy, FeatureSpec]:
        spec = FeatureSpec(self.feature, period=self.period)
        items = feature_combinations(
            name=self.name,
            instrument=self.instrument,
            timeframe=self.timeframe,
            specifications=(spec,),
            thresholds=(self.threshold,),
            stop_distance=self.stop_distance,
            take_distance=self.take_distance,
            quantity=self.quantity,
        )
        strategy: ComposedStrategy = next(items)
        if strategy.configuration_digest != self.configuration:
            raise ValueError("strategy artifact differs from the configured frozen definition")
        return strategy, spec


class OfflineSettings(Contract):
    trust: IntegrationTrust
    accounts: dict[Identifier, AccountIdentity] = Field(min_length=1, max_length=100)
    bindings: tuple[StrategyBinding, ...] = Field(min_length=1, max_length=128)
    reviewers: frozenset[Identifier] = Field(min_length=1)
    at: UtcTime
    notifications: bool = True
    dashboard_port: int | None = Field(default=None, ge=0, le=65535)
    research_target: int | None = Field(default=None, ge=1, le=64)
