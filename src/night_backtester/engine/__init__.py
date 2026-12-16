"""Night Backtester engine adapters — interfaces to VISHNU research engines."""

from .interfaces import (
    StrategyGenerator,
    SharedFeatureFactory,
    ScreeningEngine,
    BacktestingEngine,
    ValidationEngine,
    OptimizationEngine,
    RankingEngine,
)
from .vishnu_adapters import (
    VishnuStrategyGeneratorAdapter,
    VishnuFeatureFactoryAdapter,
    VishnuScreeningAdapter,
    VishnuBacktestAdapter,
    VishnuValidationAdapter,
    VishnuOptimizationAdapter,
    VishnuRankingAdapter,
)
from .mock_engines import (
    MockStrategyGenerator,
    MockSharedFeatureFactory,
    MockScreeningEngine,
    MockBacktestingEngine,
    MockValidationEngine,
    MockOptimizationEngine,
    MockRankingEngine,
)
from .v11_adapter import (
    V11ResearchEngine,
    V11ExecutionResult,
    serialize_v11_job_for_checkpoint,
    deserialize_v11_job_from_checkpoint,
)

__all__ = [
    "StrategyGenerator",
    "SharedFeatureFactory",
    "ScreeningEngine",
    "BacktestingEngine",
    "ValidationEngine",
    "OptimizationEngine",
    "RankingEngine",
    "VishnuStrategyGeneratorAdapter",
    "VishnuFeatureFactoryAdapter",
    "VishnuScreeningAdapter",
    "VishnuBacktestAdapter",
    "VishnuValidationAdapter",
    "VishnuOptimizationAdapter",
    "VishnuRankingAdapter",
    "MockStrategyGenerator",
    "MockSharedFeatureFactory",
    "MockScreeningEngine",
    "MockBacktestingEngine",
    "MockValidationEngine",
    "MockOptimizationEngine",
    "MockRankingEngine",
    "V11ResearchEngine",
    "V11EngineConfig",
    "V11ResearchJob",
]