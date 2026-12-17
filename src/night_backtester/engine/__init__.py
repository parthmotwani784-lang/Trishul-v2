"""Night Backtester engine adapters — interfaces to VISHNU research engines."""

from .interfaces import (
    BacktestingEngine,
    OptimizationEngine,
    RankingEngine,
    ScreeningEngine,
    SharedFeatureFactory,
    StrategyGenerator,
    ValidationEngine,
)
from .mock_engines import (
    MockBacktestingEngine,
    MockOptimizationEngine,
    MockRankingEngine,
    MockScreeningEngine,
    MockSharedFeatureFactory,
    MockStrategyGenerator,
    MockValidationEngine,
)
from .v11_adapter import (
    V11ExecutionResult,
    V11ResearchEngine,
    deserialize_v11_job_from_checkpoint,
    serialize_v11_job_for_checkpoint,
)

__all__ = [
    "StrategyGenerator",
    "SharedFeatureFactory",
    "ScreeningEngine",
    "BacktestingEngine",
    "ValidationEngine",
    "OptimizationEngine",
    "RankingEngine",
    "MockStrategyGenerator",
    "MockSharedFeatureFactory",
    "MockScreeningEngine",
    "MockBacktestingEngine",
    "MockValidationEngine",
    "MockOptimizationEngine",
    "MockRankingEngine",
    "V11ResearchEngine",
    "V11ExecutionResult",
    "deserialize_v11_job_from_checkpoint",
    "serialize_v11_job_for_checkpoint",
]
