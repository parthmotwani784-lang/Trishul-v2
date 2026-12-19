"""TRISHUL V2 — Prop Firm Simulator Foundation.

Offline simulation and testing environment for evaluating the complete TRISHUL V2
trading system against historical market data under realistic prop firm conditions.
"""

from .accounting import PayoutAccountant
from .clock import VirtualClock
from .contracts import (
    AccountLifecycleStage,
    CashFlowEvent,
    CashFlowType,
    ChallengeConfig,
    ExecutionScenario,
    FaultInjectionPoint,
    FeeSchedule,
    FirmAccountBinding,
    PayoutPolicy,
    ScenarioDefinition,
    ScenarioResult,
    SimulatorCheckpoint,
    SimulatorConfig,
    SimulatorFault,
    SimulatorReport,
)
from .execution_scenarios import ScenarioBroker, ScenarioControls
from .faults import FaultInjector
from .lifecycle import AccountLifecycle, LifecycleTransition
from .replay import ReplayBatch, ReplayController, ReplayEvent, ReplayPartition
from .reporting import ReportSection, SimulationReporter
from .scenarios import ScenarioRunner

__all__ = [
    # Contracts
    "AccountLifecycleStage",
    "ChallengeConfig",
    "ExecutionScenario",
    "FeeSchedule",
    "FirmAccountBinding",
    "PayoutPolicy",
    "SimulatorCheckpoint",
    "SimulatorConfig",
    "SimulatorFault",
    "SimulatorReport",
    # Core modules
    "VirtualClock",
    "ReplayController",
    "ReplayPartition",
    "ReplayBatch",
    "ReplayEvent",
    "AccountLifecycle",
    "LifecycleTransition",
    "ScenarioBroker",
    "ScenarioControls",
    "PayoutAccountant",
    "CashFlowEvent",
    "CashFlowType",
    "FaultInjector",
    "FaultInjectionPoint",
    "ScenarioRunner",
    "ScenarioDefinition",
    "ScenarioResult",
    "SimulationReporter",
    "ReportSection",
]
