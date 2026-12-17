"""Night Backtester — Autonomous Quantitative Research Orchestration for TRISHUL V2.

This package provides the orchestration layer that automates VISHNU research cycles,
managing compute providers, persistent research memory, checkpoint/resume, and
morning intelligence reports. VISHNU remains a standalone research engine with
local/offline execution as default and optional remote compute.
"""

from .contracts.checkpoint import (
    CheckpointMetadata,
    PipelineCheckpoint,
    PipelinePhase,
)
from .contracts.research import (
    BacktestResult,
    Eligibility,
    MorningReport,
    OptimizationResult,
    ResearchDataset,
    ResearchJob,
    ResearchOutcome,
    ResearchStrategy,
    ScreeningResult,
    ValidationEvidence,
)
from .engine.interfaces import (
    BacktestingEngine,
    OptimizationEngine,
    RankingEngine,
    ScreeningEngine,
    SharedFeatureFactory,
    StrategyGenerator,
    ValidationEngine,
)
from .engine.mock_engines import (
    MockBacktestingEngine,
    MockOptimizationEngine,
    MockRankingEngine,
    MockScreeningEngine,
    MockSharedFeatureFactory,
    MockStrategyGenerator,
    MockValidationEngine,
)
from .orchestrator import NightOrchestrator, create_orchestrator
from .ports.compute import (
    BaseComputeProvider,
    ComputeProvider,
    ExecutionHandle,
    ExecutionStatus,
    JobResults,
    LocalProvider,
    MockKaggleProvider,
    PreparedJob,
    ResourceRequest,
)
from .ports.persistence import CheckpointStore, JobQueue, ResearchMemory
from .ports.persistence_impl import DuckDBResearchMemory, SQLiteCheckpointStore, SQLiteJobQueue
from .reporter import MorningReporter, render_morning_report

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
