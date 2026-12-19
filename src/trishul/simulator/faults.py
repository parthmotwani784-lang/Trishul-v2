"""Fault Injection Framework for Deterministic Scenario Testing.

Provides a structured fault injection system with predefined fault types,
injection points in the simulation pipeline, and deterministic triggering.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from trishul.simulator.contracts import (
    FaultInjectionPoint,
    SimulatorFault,
    SimulatorFaultType,
)


@dataclass(frozen=True, slots=True)
class FaultEffect:
    """Result of a fault injection."""

    fault_id: str
    injected_at: datetime
    injection_point: FaultInjectionPoint
    success: bool
    message: str
    modified_state: dict[str, Any] = field(default_factory=dict)


class FaultInjector:
    """Manages deterministic fault injection across the simulation pipeline.

    Features:
    - Predefined fault types with configurable parameters
    - Injection points at key pipeline stages
    - Deterministic triggering (time-based, condition-based, random-seeded)
    - Fault chaining and cascading effects
    - Recording for reproducibility
    """

    def __init__(self, seed: int = 0) -> None:
        self._rng = random.Random(seed)
        self._scheduled_faults: list[SimulatorFault] = []
        self._active_faults: dict[str, SimulatorFault] = {}
        self._injection_history: list[FaultEffect] = []
        self._injection_points: dict[
            FaultInjectionPoint,
            list[Callable[[SimulatorFault, dict[str, Any]], FaultEffect]],
        ] = {point: [] for point in FaultInjectionPoint}
        self._fault_counter = 0

    def schedule_fault(self, fault: SimulatorFault) -> str:
        """Schedule a fault for injection. Returns fault ID."""
        self._scheduled_faults.append(fault)
        return f"fault-{len(self._scheduled_faults)}"

    def schedule_faults(self, faults: list[SimulatorFault]) -> list[str]:
        """Schedule multiple faults."""
        return [self.schedule_fault(f) for f in faults]

    def register_injection_point(
        self,
        point: FaultInjectionPoint,
        handler: Callable[[SimulatorFault, dict[str, Any]], FaultEffect],
    ) -> None:
        """Register a handler for a specific injection point."""
        self._injection_points[point].append(handler)

    def trigger_at_point(
        self,
        point: FaultInjectionPoint,
        context: dict[str, Any],
    ) -> list[FaultEffect]:
        """Check and trigger any faults scheduled for this injection point.

        Args:
            point: Pipeline injection point
            context: Current simulation context (time, account, instrument, etc.)

        Returns:
            List of fault effects applied
        """
        effects = []
        current_time = context.get("current_time", datetime.now(UTC))
        current_account = context.get("account")
        current_instrument = context.get("instrument")

        # Check scheduled faults
        remaining_faults = []
        for fault in self._scheduled_faults:
            if self._should_trigger(
                fault, current_time, current_account, current_instrument, point
            ):
                # Execute fault
                for handler in self._injection_points[point]:
                    try:
                        effect = handler(fault, context)
                        effects.append(effect)
                        self._injection_history.append(effect)
                        if effect.success:
                            self._active_faults[fault.fault_type.value] = fault
                    except Exception as e:
                        effects.append(
                            FaultEffect(
                                fault_id=fault.fault_type.value,
                                injected_at=current_time,
                                injection_point=point,
                                success=False,
                                message=f"Handler error: {e}",
                            )
                        )
            else:
                remaining_faults.append(fault)

        self._scheduled_faults = remaining_faults

        # Check active faults for expiration
        self._expire_faults(current_time)

        return effects

    def _should_trigger(
        self,
        fault: SimulatorFault,
        current_time: datetime,
        current_account: str | None,
        current_instrument: str | None,
        current_point: FaultInjectionPoint,
    ) -> bool:
        """Determine if a fault should trigger now."""
        # Injection point filter
        if fault.target_injection_point and fault.target_injection_point != current_point:
            return False

        # Time-based trigger
        if fault.trigger_at and current_time >= fault.trigger_at:
            return True

        # Account filter
        if fault.target_account and fault.target_account != current_account:
            return False

        # Instrument filter
        if fault.target_instrument and fault.target_instrument != current_instrument:
            return False

        # Condition-based trigger (simplified - would use expression evaluator)
        if fault.trigger_condition:
            # In production, would evaluate expression against context
            return self._rng.random() < 0.1  # 10% chance if condition present

        # No explicit trigger - trigger on first matching injection point
        if not fault.trigger_at and not fault.trigger_condition:
            return True

        return False

    def _expire_faults(self, current_time: datetime) -> None:
        """Expire active faults that have exceeded their duration."""
        expired: list[str] = []
        for _fault_type, fault in self._active_faults.items():
            # Faults with duration=0 are permanent until manually cleared
            if fault.duration_seconds > 0:
                # Would need injection time tracking; simplified here
                pass
        for fault_type in expired:
            del self._active_faults[fault_type]

    def inject_now(
        self,
        fault_type: SimulatorFaultType,
        point: FaultInjectionPoint,
        context: dict[str, Any],
        parameters: dict[str, Any] | None = None,
        duration_seconds: int = 0,
    ) -> FaultEffect:
        """Immediately inject a fault at a specific point."""
        fault = SimulatorFault(
            fault_type=fault_type,
            parameters=parameters or {},
            duration_seconds=duration_seconds,
        )
        effects = []
        for handler in self._injection_points[point]:
            try:
                effect = handler(fault, context)
                effects.append(effect)
                self._injection_history.append(effect)
            except Exception as e:
                effects.append(
                    FaultEffect(
                        fault_id=fault_type.value,
                        injected_at=datetime.now(UTC),
                        injection_point=point,
                        success=False,
                        message=f"Handler error: {e}",
                    )
                )

        return (
            effects[0]
            if effects
            else FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=point,
                success=False,
                message="No handlers registered",
            )
        )

    def clear_fault(self, fault_type: SimulatorFaultType) -> bool:
        """Manually clear an active fault."""
        if fault_type.value in self._active_faults:
            del self._active_faults[fault_type.value]
            return True
        return False

    def clear_all_faults(self) -> None:
        """Clear all active and scheduled faults."""
        self._active_faults.clear()
        self._scheduled_faults.clear()

    def get_history(self) -> list[FaultEffect]:
        """Get fault injection history."""
        return list(self._injection_history)

    def get_active_faults(self) -> dict[str, SimulatorFault]:
        """Get currently active faults."""
        return dict(self._active_faults)

    def get_scheduled_faults(self) -> list[SimulatorFault]:
        """Get pending scheduled faults."""
        return list(self._scheduled_faults)

    def reset(self) -> None:
        """Reset injector state."""
        self._scheduled_faults.clear()
        self._active_faults.clear()
        self._injection_history.clear()
        self._fault_counter = 0


# =============================================================================
# Built-in Fault Handlers
# =============================================================================


def create_data_read_fault_handler() -> Callable[[SimulatorFault, dict[str, Any]], FaultEffect]:
    """Handler for DATA_READ injection point."""

    def handler(fault: SimulatorFault, context: dict[str, Any]) -> FaultEffect:
        fault_type = fault.fault_type
        params = fault.parameters

        if fault_type == SimulatorFaultType.MISSING_MARKET_DATA:
            # Return empty data
            return FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.DATA_READ,
                success=True,
                message="Returned empty market data",
                modified_state={"data": []},
            )
        elif fault_type == SimulatorFaultType.STALE_MARKET_DATA:
            # Return old data
            stale_seconds = params.get("stale_seconds", 60)
            return FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.DATA_READ,
                success=True,
                message=f"Returned stale data (>{stale_seconds}s old)",
                modified_state={"stale_seconds": stale_seconds},
            )
        elif fault_type == SimulatorFaultType.DUPLICATE_EVENTS:
            return FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.DATA_READ,
                success=True,
                message="Injected duplicate events",
                modified_state={"duplicate": True},
            )

        return FaultEffect(
            fault_id=fault_type.value,
            injected_at=datetime.now(UTC),
            injection_point=FaultInjectionPoint.DATA_READ,
            success=False,
            message=f"No handler for {fault_type} at DATA_READ",
        )

    return handler


def create_replay_merge_fault_handler() -> Callable[[SimulatorFault, dict[str, Any]], FaultEffect]:
    """Handler for REPLAY_MERGE injection point."""

    def handler(fault: SimulatorFault, context: dict[str, Any]) -> FaultEffect:
        fault_type = fault.fault_type

        if fault_type == SimulatorFaultType.OUT_OF_ORDER_EVENTS:
            return FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.REPLAY_MERGE,
                success=True,
                message="Injected out-of-order events",
                modified_state={"reorder": True},
            )
        elif fault_type == SimulatorFaultType.DUPLICATE_EVENTS:
            return FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.REPLAY_MERGE,
                success=True,
                message="Injected duplicate events in merge",
                modified_state={"duplicate": True},
            )

        return FaultEffect(
            fault_id=fault_type.value,
            injected_at=datetime.now(UTC),
            injection_point=FaultInjectionPoint.REPLAY_MERGE,
            success=False,
            message=f"No handler for {fault_type} at REPLAY_MERGE",
        )

    return handler


def create_virtual_clock_fault_handler() -> Callable[[SimulatorFault, dict[str, Any]], FaultEffect]:
    """Handler for VIRTUAL_CLOCK injection point."""

    def handler(fault: SimulatorFault, context: dict[str, Any]) -> FaultEffect:
        fault_type = fault.fault_type
        params = fault.parameters

        if fault_type == SimulatorFaultType.DST_BOUNDARY:
            return FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.VIRTUAL_CLOCK,
                success=True,
                message="Simulated DST boundary transition",
                modified_state={"dst_transition": True, "fold": params.get("fold", "first")},
            )
        elif fault_type == SimulatorFaultType.PROCESS_CRASH:
            return FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.VIRTUAL_CLOCK,
                success=True,
                message="Simulated process crash",
                modified_state={"crash": True},
            )

        return FaultEffect(
            fault_id=fault_type.value,
            injected_at=datetime.now(UTC),
            injection_point=FaultInjectionPoint.VIRTUAL_CLOCK,
            success=False,
            message=f"No handler for {fault_type} at VIRTUAL_CLOCK",
        )

    return handler


def create_broker_process_fault_handler() -> Callable[
    [SimulatorFault, dict[str, Any]], FaultEffect
]:
    """Handler for BROKER_PROCESS injection point."""

    def handler(fault: SimulatorFault, context: dict[str, Any]) -> FaultEffect:
        fault_type = fault.fault_type
        params = fault.parameters

        if fault_type == SimulatorFaultType.SPREAD_EXPANSION:
            multiplier = params.get("multiplier", Decimal(5))
            return FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.BROKER_PROCESS,
                success=True,
                message=f"Spread expanded by {multiplier}x",
                modified_state={"spread_multiplier": multiplier},
            )
        elif fault_type == SimulatorFaultType.MARKET_GAP:
            gap_ticks = params.get("gap_ticks", 50)
            return FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.BROKER_PROCESS,
                success=True,
                message=f"Injected market gap of {gap_ticks} ticks",
                modified_state={"gap_ticks": gap_ticks},
            )
        elif fault_type == SimulatorFaultType.LOST_ACK:
            return FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.BROKER_PROCESS,
                success=True,
                message="Simulated lost acknowledgement",
                modified_state={"lose_ack": True},
            )
        elif fault_type == SimulatorFaultType.CONNECTION_FAILURE:
            return FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.BROKER_PROCESS,
                success=True,
                message="Simulated connection failure",
                modified_state={"connection_failed": True},
            )

        return FaultEffect(
            fault_id=fault_type.value,
            injected_at=datetime.now(UTC),
            injection_point=FaultInjectionPoint.BROKER_PROCESS,
            success=False,
            message=f"No handler for {fault_type} at BROKER_PROCESS",
        )

    return handler


def create_checkpoint_fault_handler() -> Callable[[SimulatorFault, dict[str, Any]], FaultEffect]:
    """Handler for CHECKPOINT_WRITE/READ injection points."""

    def handler(fault: SimulatorFault, context: dict[str, Any]) -> FaultEffect:
        fault_type = fault.fault_type
        params = fault.parameters

        if fault_type == SimulatorFaultType.DATABASE_CONTENTION:
            return FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.CHECKPOINT_WRITE,
                success=True,
                message="Simulated database contention",
                modified_state={"contention": True, "retry": params.get("retry", True)},
            )
        elif fault_type == SimulatorFaultType.INTERRUPTED_REPLAY:
            return FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.CHECKPOINT_WRITE,
                success=True,
                message="Simulated interrupted replay (checkpoint corruption)",
                modified_state={"corrupt_checkpoint": True},
            )
        elif fault_type == SimulatorFaultType.INCORRECT_BASELINE_RESTART:
            return FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.CHECKPOINT_READ,
                success=True,
                message="Simulated incorrect baseline on restart",
                modified_state={"wrong_baseline": True},
            )

        return FaultEffect(
            fault_id=fault_type.value,
            injected_at=datetime.now(UTC),
            injection_point=FaultInjectionPoint.CHECKPOINT_WRITE,
            success=False,
            message=f"No handler for {fault_type} at CHECKPOINT",
        )

    return handler


def create_drawdown_breach_fault_handler() -> Callable[
    [SimulatorFault, dict[str, Any]], FaultEffect
]:
    """Handler for GUARDIAN_CHECK injection point."""

    def handler(fault: SimulatorFault, context: dict[str, Any]) -> FaultEffect:
        fault_type = fault.fault_type

        if fault_type == SimulatorFaultType.DRAWDOWN_BREACH_INTRABAR:
            return FaultEffect(
                fault_id=fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.GUARDIAN_CHECK,
                success=True,
                message="Simulated drawdown breach between candles",
                modified_state={"intrabar_breach": True},
            )

        return FaultEffect(
            fault_id=fault_type.value,
            injected_at=datetime.now(UTC),
            injection_point=FaultInjectionPoint.GUARDIAN_CHECK,
            success=False,
            message=f"No handler for {fault_type} at GUARDIAN_CHECK",
        )

    return handler


def register_default_handlers(injector: FaultInjector) -> None:
    """Register all default fault handlers with the injector."""
    injector.register_injection_point(
        FaultInjectionPoint.DATA_READ, create_data_read_fault_handler()
    )
    injector.register_injection_point(
        FaultInjectionPoint.DATA_NORMALIZE, create_data_read_fault_handler()
    )
    injector.register_injection_point(
        FaultInjectionPoint.REPLAY_MERGE, create_replay_merge_fault_handler()
    )
    injector.register_injection_point(
        FaultInjectionPoint.VIRTUAL_CLOCK, create_virtual_clock_fault_handler()
    )
    injector.register_injection_point(
        FaultInjectionPoint.BROKER_PROCESS, create_broker_process_fault_handler()
    )
    injector.register_injection_point(
        FaultInjectionPoint.BROKER_TRANSITION, create_broker_process_fault_handler()
    )
    injector.register_injection_point(
        FaultInjectionPoint.CHECKPOINT_WRITE, create_checkpoint_fault_handler()
    )
    injector.register_injection_point(
        FaultInjectionPoint.CHECKPOINT_READ, create_checkpoint_fault_handler()
    )
    injector.register_injection_point(
        FaultInjectionPoint.GUARDIAN_CHECK, create_drawdown_breach_fault_handler()
    )
    # Additional points can be registered as needed


# =============================================================================
# Predefined Fault Scenarios
# =============================================================================


def create_stress_fault_suite(seed: int = 0) -> tuple[SimulatorFault, ...]:
    """Create a standard stress testing fault suite."""
    return (
        SimulatorFault(
            fault_type=SimulatorFaultType.STALE_MARKET_DATA,
            parameters={"stale_seconds": 120},
            trigger_condition="random",
            duration_seconds=300,
        ),
        SimulatorFault(
            fault_type=SimulatorFaultType.SPREAD_EXPANSION,
            parameters={"multiplier": Decimal(10)},
            trigger_condition="high_volatility",
            duration_seconds=60,
        ),
        SimulatorFault(
            fault_type=SimulatorFaultType.MARKET_GAP,
            parameters={"gap_ticks": 100},
            trigger_condition="news_event",
            duration_seconds=0,
        ),
        SimulatorFault(
            fault_type=SimulatorFaultType.LOST_ACK,
            parameters={},
            trigger_condition="random",
            duration_seconds=0,
        ),
        SimulatorFault(
            fault_type=SimulatorFaultType.CONNECTION_FAILURE,
            parameters={"recovery_seconds": 30},
            trigger_condition="random",
            duration_seconds=30,
        ),
        SimulatorFault(
            fault_type=SimulatorFaultType.DST_BOUNDARY,
            parameters={"fold": "reject"},
            trigger_condition="dst_transition",
            duration_seconds=3600,
        ),
    )


def create_recovery_fault_suite(seed: int = 0) -> list[SimulatorFault]:
    """Create a fault suite focused on recovery testing."""
    return [
        SimulatorFault(
            fault_type=SimulatorFaultType.PROCESS_CRASH,
            parameters={},
            trigger_at=None,  # Manual trigger
            duration_seconds=0,
        ),
        SimulatorFault(
            fault_type=SimulatorFaultType.INTERRUPTED_REPLAY,
            parameters={},
            trigger_at=None,
            duration_seconds=0,
        ),
        SimulatorFault(
            fault_type=SimulatorFaultType.INCORRECT_BASELINE_RESTART,
            parameters={},
            trigger_at=None,
            duration_seconds=0,
        ),
        SimulatorFault(
            fault_type=SimulatorFaultType.DATABASE_CONTENTION,
            parameters={"retry": True},
            trigger_condition="high_load",
            duration_seconds=10,
        ),
    ]
