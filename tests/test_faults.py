"""Tests for FaultInjector."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from trishul.simulator.contracts import (
    FaultInjectionPoint,
    SimulatorFault,
    SimulatorFaultType,
)
from trishul.simulator.faults import FaultInjector, register_default_handlers


class TestFaultInjector:
    def setup_method(self):
        self.injector = FaultInjector(seed=42)

    def test_schedule_fault(self):
        fault = SimulatorFault(fault_type=SimulatorFaultType.STALE_MARKET_DATA)
        fault_id = self.injector.schedule_fault(fault)
        assert fault_id is not None
        assert len(self.injector.get_scheduled_faults()) == 1

    def test_schedule_multiple_faults(self):
        faults = [
            SimulatorFault(fault_type=SimulatorFaultType.STALE_MARKET_DATA),
            SimulatorFault(fault_type=SimulatorFaultType.MARKET_GAP),
            SimulatorFault(fault_type=SimulatorFaultType.LOST_ACK),
        ]
        ids = self.injector.schedule_faults(faults)
        assert len(ids) == 3
        assert len(self.injector.get_scheduled_faults()) == 3

    def test_register_handler(self):
        def dummy_handler(fault, context):
            from trishul.simulator.faults import FaultEffect

            return FaultEffect(
                fault_id=fault.fault_type.value,
                injected_at=datetime.now(UTC),
                injection_point=FaultInjectionPoint.DATA_READ,
                success=True,
                message="Test",
            )

        self.injector.register_injection_point(FaultInjectionPoint.DATA_READ, dummy_handler)
        # Handler registered successfully

    def test_trigger_at_point(self):
        register_default_handlers(self.injector)

        fault = SimulatorFault(
            fault_type=SimulatorFaultType.MISSING_MARKET_DATA,
            target_injection_point=FaultInjectionPoint.DATA_READ,
        )
        self.injector.schedule_fault(fault)

        context = {
            "current_time": datetime.now(UTC),
            "account": "test_001",
            "instrument": "XAUUSD",
        }

        effects = self.injector.trigger_at_point(FaultInjectionPoint.DATA_READ, context)
        assert len(effects) == 1
        assert effects[0].success
        assert effects[0].injection_point == FaultInjectionPoint.DATA_READ

    def test_time_based_trigger(self):
        register_default_handlers(self.injector)

        trigger_time = datetime.now(UTC) + timedelta(seconds=1)
        fault = SimulatorFault(
            fault_type=SimulatorFaultType.STALE_MARKET_DATA,
            trigger_at=trigger_time,
        )
        self.injector.schedule_fault(fault)

        # Before trigger time - should not fire
        context = {"current_time": datetime.now(UTC)}
        effects = self.injector.trigger_at_point(FaultInjectionPoint.DATA_READ, context)
        assert len(effects) == 0

        # After trigger time - should fire
        context = {"current_time": trigger_time + timedelta(seconds=1)}
        effects = self.injector.trigger_at_point(FaultInjectionPoint.DATA_READ, context)
        assert len(effects) == 1

    def test_account_filter(self):
        register_default_handlers(self.injector)

        fault = SimulatorFault(
            fault_type=SimulatorFaultType.STALE_MARKET_DATA,
            target_account="account_001",
        )
        self.injector.schedule_fault(fault)

        # Different account - should not fire
        context = {"current_time": datetime.now(UTC), "account": "account_002"}
        effects = self.injector.trigger_at_point(FaultInjectionPoint.DATA_READ, context)
        assert len(effects) == 0

        # Matching account - should fire
        context = {"current_time": datetime.now(UTC), "account": "account_001"}
        effects = self.injector.trigger_at_point(FaultInjectionPoint.DATA_READ, context)
        assert len(effects) == 1

    def test_inject_now(self):
        register_default_handlers(self.injector)

        context = {"current_time": datetime.now(UTC)}
        effect = self.injector.inject_now(
            SimulatorFaultType.SPREAD_EXPANSION,
            FaultInjectionPoint.BROKER_PROCESS,
            context,
            parameters={"multiplier": Decimal(5)},
        )

        assert effect.success
        assert effect.injection_point == FaultInjectionPoint.BROKER_PROCESS
        assert effect.modified_state["spread_multiplier"] == Decimal(5)

    def test_clear_fault(self):
        register_default_handlers(self.injector)

        fault = SimulatorFault(fault_type=SimulatorFaultType.CONNECTION_FAILURE)
        self.injector.schedule_fault(fault)

        # Trigger to make it active
        context = {"current_time": datetime.now(UTC)}
        self.injector.trigger_at_point(FaultInjectionPoint.BROKER_PROCESS, context)

        assert SimulatorFaultType.CONNECTION_FAILURE.value in self.injector.get_active_faults()

        # Clear it
        result = self.injector.clear_fault(SimulatorFaultType.CONNECTION_FAILURE)
        assert result is True
        assert SimulatorFaultType.CONNECTION_FAILURE.value not in self.injector.get_active_faults()

    def test_clear_all(self):
        faults = [
            SimulatorFault(fault_type=SimulatorFaultType.STALE_MARKET_DATA),
            SimulatorFault(fault_type=SimulatorFaultType.MARKET_GAP),
        ]
        self.injector.schedule_faults(faults)
        self.injector.clear_all_faults()
        assert len(self.injector.get_scheduled_faults()) == 0
        assert len(self.injector.get_active_faults()) == 0

    def test_history(self):
        register_default_handlers(self.injector)

        fault = SimulatorFault(fault_type=SimulatorFaultType.STALE_MARKET_DATA)
        self.injector.schedule_fault(fault)

        context = {"current_time": datetime.now(UTC)}
        self.injector.trigger_at_point(FaultInjectionPoint.DATA_READ, context)

        history = self.injector.get_history()
        assert len(history) == 1
        assert history[0].fault_id == SimulatorFaultType.STALE_MARKET_DATA.value

    def test_reset(self):
        self.injector.schedule_fault(
            SimulatorFault(fault_type=SimulatorFaultType.STALE_MARKET_DATA)
        )
        self.injector.reset()
        assert len(self.injector.get_scheduled_faults()) == 0
        assert len(self.injector.get_active_faults()) == 0
        assert len(self.injector.get_history()) == 0


class TestPredefinedFaultSuites:
    def test_stress_fault_suite(self):
        from trishul.simulator.faults import create_stress_fault_suite

        suite = create_stress_fault_suite()
        assert len(suite) == 6
        fault_types = {f.fault_type for f in suite}
        assert SimulatorFaultType.STALE_MARKET_DATA in fault_types
        assert SimulatorFaultType.SPREAD_EXPANSION in fault_types
        assert SimulatorFaultType.MARKET_GAP in fault_types
        assert SimulatorFaultType.LOST_ACK in fault_types
        assert SimulatorFaultType.CONNECTION_FAILURE in fault_types
        assert SimulatorFaultType.DST_BOUNDARY in fault_types

    def test_recovery_fault_suite(self):
        from trishul.simulator.faults import create_recovery_fault_suite

        suite = create_recovery_fault_suite()
        assert len(suite) == 4
        fault_types = {f.fault_type for f in suite}
        assert SimulatorFaultType.PROCESS_CRASH in fault_types
        assert SimulatorFaultType.INTERRUPTED_REPLAY in fault_types
        assert SimulatorFaultType.INCORRECT_BASELINE_RESTART in fault_types
        assert SimulatorFaultType.DATABASE_CONTENTION in fault_types
