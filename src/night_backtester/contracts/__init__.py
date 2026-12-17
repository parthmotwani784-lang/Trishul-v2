"""Night Backtester research contracts — no execution authority."""

from .checkpoint import CheckpointMetadata, PipelineCheckpoint, PipelinePhase
from .research import (
    BacktestResult,
    ComputeProvider,
    Eligibility,
    MorningReport,
    OptimizationResult,
    ProviderCapacity,
    ResearchBar,
    ResearchDataset,
    ResearchJob,
    ResearchOutcome,
    ResearchStrategy,
    ScreeningResult,
    SessionGap,
    ValidationEvidence,
)

__all__ = [
    "ResearchDataset",
    "ResearchStrategy",
    "ResearchJob",
    "ResearchOutcome",
    "ValidationEvidence",
    "MorningReport",
    "ComputeProvider",
    "ProviderCapacity",
    "Eligibility",
    "ScreeningResult",
    "BacktestResult",
    "OptimizationResult",
    "ResearchBar",
    "SessionGap",
    "PipelineCheckpoint",
    "CheckpointMetadata",
    "PipelinePhase",
]
