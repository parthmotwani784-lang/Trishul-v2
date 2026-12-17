"""Night Backtester ports — provider-independent interfaces and implementations."""

from .compute import (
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
from .persistence import CheckpointStore, JobQueue, ResearchMemory
from .persistence_impl import DuckDBResearchMemory, SQLiteCheckpointStore, SQLiteJobQueue

__all__ = [
    "ComputeProvider",
    "BaseComputeProvider",
    "LocalProvider",
    "MockKaggleProvider",
    "PreparedJob",
    "ExecutionHandle",
    "JobResults",
    "ExecutionStatus",
    "ResourceRequest",
    "ResearchMemory",
    "CheckpointStore",
    "JobQueue",
    "DuckDBResearchMemory",
    "SQLiteCheckpointStore",
    "SQLiteJobQueue",
]
