"""Night Backtester research contracts — no execution authority."""

from .research import (
    ResearchDataset,
    ResearchStrategy,
    ResearchJob,
    ResearchOutcome,
    ValidationEvidence,
    MorningReport,
    ComputeProvider,
    ProviderCapacity,
    Eligibility,
    ScreeningResult,
    BacktestResult,
    OptimizationResult,
    ResearchBar,
    SessionGap,
)
from .checkpoint import PipelineCheckpoint, CheckpointMetadata, PipelinePhase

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