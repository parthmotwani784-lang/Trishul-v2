"""Night Backtester ports — provider-independent interfaces and implementations."""

from .compute import (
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
from .persistence import ResearchMemory, CheckpointStore, JobQueue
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