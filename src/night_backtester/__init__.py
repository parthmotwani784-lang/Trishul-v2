"""Night Backtester — Autonomous Quantitative Research Orchestration for TRISHUL V2.

This package provides the orchestration layer that automates VISHNU research cycles,
managing compute providers, persistent research memory, checkpoint/resume, and
morning intelligence reports. VISHNU remains a standalone research engine with
local/offline execution as default and optional remote compute.
"""

from .orchestrator import NightOrchestrator, create_orchestrator
from .reporter import MorningReporter, render_morning_report
from .engine.interfaces import (
    StrategyGenerator,
    SharedFeatureFactory,
    ScreeningEngine,
    BacktestingEngine,
    ValidationEngine,
    OptimizationEngine,
    RankingEngine,
)
from .engine.mock_engines import (
    MockStrategyGenerator,
    MockSharedFeatureFactory,
    MockScreeningEngine,
    MockBacktestingEngine,
    MockValidationEngine,
    MockOptimizationEngine,
    MockRankingEngine,
)
from .ports.compute import (
    ComputeProvider,
    BaseComputeProvider,
    LocalProvider,
    MockKaggleProvider,
    PreparedJob,
    ExecutionHandle,
    JobResults,
    ExecutionStatus,
    ResourceRequest,
)
from .ports.persistence import ResearchMemory, CheckpointStore, JobQueue
from .ports.persistence_impl import DuckDBResearchMemory, SQLiteCheckpointStore, SQLiteJobQueue
from .contracts.research import (
    ResearchDataset,
    ResearchJob,
    ResearchOutcome,
    ResearchStrategy,
    ValidationEvidence,
    MorningReport,
    Eligibility,
    ScreeningResult,
    BacktestResult,
    OptimizationResult,
)
from .contracts.checkpoint import (
    PipelineCheckpoint,
    CheckpointMetadata,
    PipelinePhase,
)

__version__ = "0.1.0"

__all__ = [
    # Orchestrator
    "NightOrchestrator",
    "create_orchestrator",
    # Reporter
    "MorningReporter",
    "render_morning_report",
    # Engine interfaces
    "StrategyGenerator",
    "SharedFeatureFactory",
    "ScreeningEngine",
    "BacktestingEngine",
    "ValidationEngine",
    "OptimizationEngine",
    "RankingEngine",
    # Mock engines
    "MockStrategyGenerator",
    "MockSharedFeatureFactory",
    "MockScreeningEngine",
    "MockBacktestingEngine",
    "MockValidationEngine",
    "MockOptimizationEngine",
    "MockRankingEngine",
    # Compute providers
    "ComputeProvider",
    "BaseComputeProvider",
    "LocalProvider",
    "MockKaggleProvider",
    "PreparedJob",
    "ExecutionHandle",
    "JobResults",
    "ExecutionStatus",
    "ResourceRequest",
    # Persistence
    "ResearchMemory",
    "CheckpointStore",
    "JobQueue",
    "DuckDBResearchMemory",
    "SQLiteCheckpointStore",
    "SQLiteJobQueue",
    # Contracts
    "ResearchDataset",
    "ResearchJob",
    "ResearchOutcome",
    "ResearchStrategy",
    "ValidationEvidence",
    "MorningReport",
    "Eligibility",
    "ScreeningResult",
    "BacktestResult",
    "OptimizationResult",
    "PipelineCheckpoint",
    "CheckpointMetadata",
    "PipelinePhase",
]