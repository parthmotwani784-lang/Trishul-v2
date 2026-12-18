"""Main Simulator Orchestrator.

Ties together all simulator components (replay, lifecycle, execution, accounting,
faults, reporting) into a cohesive simulation engine.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from trishul.contracts.firm import FirmObservation
from trishul.contracts.types import Identifier
from trishul.simulator.accounting import PayoutAccountant
from trishul.simulator.clock import VirtualClock, VirtualClockConfig
from trishul.simulator.contracts import (
    AccountLifecycleStage,
    ExecutionScenario,
    FirmAccountBinding,
    SimulatorCheckpoint,
    SimulatorConfig,
    SimulatorReport,
)
from trishul.simulator.execution_scenarios import ScenarioBroker, create_scenario_broker
from trishul.simulator.faults import FaultInjectionPoint, FaultInjector, register_default_handlers
from trishul.simulator.lifecycle import AccountLifecycle
from trishul.simulator.multi_account import (
    MultiAccountScenario,
    create_simulator_config_from_scenario,
)
from trishul.simulator.replay import (
    ReplayBatch,
    ReplayController,
    create_replay_controller_from_config,
)
from trishul.simulator.reporting import SimulationReporter


@dataclass(frozen=True, slots=True)
class SimulationResult:
    """Result of a simulation run."""

    config: SimulatorConfig
    report: SimulatorReport
    checkpoints: list[SimulatorCheckpoint]
    duration_seconds: float
    success: bool
    error: str | None = None


class SimulatorOrchestrator:
    """Main orchestrator for the prop firm simulator.

    Coordinates:
    - Historical replay through Data Factory
    - Virtual clock for deterministic time
    - Account lifecycle state machines
    - Execution through SHIVA simulated broker with scenarios
    - Payout and cash flow accounting
    - Fault injection
    - Reporting and checkpointing
    """

    def __init__(self, config: SimulatorConfig) -> None:
        self.config = config
        self._clock: VirtualClock | None = None
        self._replay: ReplayController | None = None
        self._lifecycles: dict[str, AccountLifecycle] = {}
        self._brokers: dict[str, ScenarioBroker] = {}
        self._accountant = PayoutAccountant(config.accounts[0].challenge_config.currency if config.accounts else "USD")
        self._fault_injector = FaultInjector(config.seed)
        self._reporter = SimulationReporter(config.simulator_id, config.model_dump().__hash__().__str__())
        self._checkpoints: list[SimulatorCheckpoint] = []
        self._running = False
        self._start_time: datetime | None = None
        self._event_count = 0

        # Initialize components
        self._initialize()

    def _initialize(self) -> None:
        """Initialize all simulator components."""
        # Virtual clock
        self._clock = VirtualClock(VirtualClockConfig(
            start_time=datetime.combine(self.config.start_date, datetime.min.time(), UTC),
            end_time=datetime.combine(self.config.end_date, datetime.max.time(), UTC),
            acceleration=float(self.config.virtual_time_acceleration),
        ))

        # Replay controller
        self._replay = create_replay_controller_from_config(self.config, self._clock)

        # Account lifecycles
        for binding in self.config.accounts:
            lifecycle = AccountLifecycle(binding, binding.challenge_config.payout_policy)
            self._lifecycles[binding.account.account_id] = lifecycle

        # Execution brokers (one per account for isolation)
        scenario = ExecutionScenario(scenario_type=self.config.execution_scenario)
        for binding in self.config.accounts:
            broker = create_scenario_broker(scenario, seed=self.config.seed + hash(binding.account.account_id))
            self._brokers[binding.account.account_id] = broker

        # Register fault handlers
        if self.config.enabled_faults:
            register_default_handlers(self._fault_injector)
            # Schedule configured faults
            for fault_type in self.config.enabled_faults:
                # Create basic fault - real implementation would use full fault config
                from trishul.simulator.contracts import SimulatorFault
                fault = SimulatorFault(fault_type=fault_type)
                self._fault_injector.schedule_fault(fault)

        # Reporter timing
        self._reporter.set_timing(datetime.now(UTC), datetime.now(UTC))

    def run(self) -> SimulationResult:
        """Run the complete simulation."""
        self._running = True
        self._start_time = datetime.now(UTC)
        self._reporter.set_timing(self._start_time, self._start_time)
        start_real = time.time()

        try:
            # Start virtual clock
            self._clock.start()

            # Main simulation loop
            while self._running and not self._replay.is_complete:
                # Process next batch
                batch = self._replay.next_batch()
                if batch is None:
                    break

                self._process_batch(batch)

                # Checkpoint periodically
                if self._event_count % self.config.checkpoint_interval == 0:
                    self._create_checkpoint()

                # Check for early termination conditions
                if self._should_terminate():
                    break

            # Final checkpoint
            self._create_checkpoint()

            # Generate report
            end_real = datetime.now(UTC)
            self._reporter.set_timing(self._start_time, end_real)
            report = self._reporter.generate_report()

            duration = time.time() - start_real
            return SimulationResult(
                config=self.config,
                report=report,
                checkpoints=self._checkpoints,
                duration_seconds=duration,
                success=True,
            )

        except Exception as e:
            end_real = datetime.now(UTC)
            self._reporter.set_timing(self._start_time or end_real, end_real)
            report = self._reporter.generate_report()
            return SimulationResult(
                config=self.config,
                report=report,
                checkpoints=self._checkpoints,
                duration_seconds=time.time() - start_real,
                success=False,
                error=str(e),
            )
        finally:
            self._running = False
            if self._clock:
                self._clock.stop()

    def _process_batch(self, batch: ReplayBatch) -> None:
        """Process a single replay batch."""
        self._event_count += len(batch.events)

        # Update virtual clock to batch time
        self._clock.advance_to(batch.virtual_time)

        # Inject faults at replay merge point
        context = {
            "current_time": batch.virtual_time,
            "batch_id": batch.batch_id,
        }
        self._fault_injector.trigger_at_point(FaultInjectionPoint.REPLAY_MERGE, context)

        # Group events by instrument for feature calculation
        events_by_instrument: dict[str, list] = {}
        for event in batch.events:
            events_by_instrument.setdefault(event.instrument, []).append(event)

        # Process each account
        for binding in self.config.accounts:
            alias = binding.account.account_id
            lifecycle = self._lifecycles[alias]
            broker = self._brokers[alias]

            # Create firm observations from replay data
            observations = self._create_observations(binding, batch.events)

            # Evaluate firm rules
            evaluation = lifecycle.evaluate_rules(binding.firm_rule, observations, batch.virtual_time)

            # Handle rule breaches
            if evaluation.status == "breach":
                for reason in evaluation.reasons:
                    lifecycle.record_rule_breach(reason)
                    self._reporter.record_rule_breach(reason)

                    # Transition lifecycle on breach
                    if reason in ("daily_breach", "overall_breach"):
                        if lifecycle.current_stage == AccountLifecycleStage.EVALUATION_ACTIVE:
                            lifecycle.transition(
                                AccountLifecycleStage.CHALLENGE_FAILED,
                                reason=f"Rule breach: {reason}",
                                timestamp=batch.virtual_time,
                            )
                        elif lifecycle.current_stage == AccountLifecycleStage.FUNDED_ACTIVATED:
                            lifecycle.transition(
                                AccountLifecycleStage.ACCOUNT_TERMINATED,
                                reason=f"Funded account breach: {reason}",
                                timestamp=batch.virtual_time,
                            )

            # Check for challenge pass (simplified)
            if lifecycle.current_stage == AccountLifecycleStage.VERIFICATION_PHASE:
                # Would check if all phases passed
                pass

            # Check payout eligibility for funded accounts
            if lifecycle.is_funded:
                eligibility = lifecycle.check_payout_eligibility(
                    current_equity=Decimal(10000),  # Would come from actual equity
                    current_balance=Decimal(10000),
                    days_since_last_payout=30,
                )
                if eligibility.eligible and lifecycle.current_stage == AccountLifecycleStage.FUNDED_ACTIVATED:
                    lifecycle.transition(
                        AccountLifecycleStage.PAYOUT_ELIGIBLE,
                        reason="Payout eligibility reached",
                        timestamp=batch.virtual_time,
                    )

            # Simulate trading activity (placeholder)
            self._simulate_account_trading(lifecycle, broker, batch.virtual_time)

        # Record system metrics
        self._reporter.record_system_metrics(events_processed=len(batch.events))

    def _create_observations(
        self,
        binding: FirmAccountBinding,
        events: list,
    ) -> list[FirmObservation]:
        """Create FirmObservation objects from replay events."""
        observations = []
        # Simplified: create one observation per day from batch
        # Real implementation would aggregate properly
        return observations

    def _simulate_account_trading(
        self,
        lifecycle: AccountLifecycle,
        broker: ScenarioBroker,
        timestamp: datetime,
    ) -> None:
        """Simulate trading activity for an account (placeholder)."""
        # This would integrate with the full TRISHUL pipeline:
        # FeatureFactory -> Strategy Evaluation -> Decision Engine -> Risk -> Guardian -> SHIVA
        # For now, record minimal metrics
        pass

    def _should_terminate(self) -> bool:
        """Check if simulation should terminate early."""
        # All accounts terminated
        if all(not lifecycle.is_active for lifecycle in self._lifecycles.values()):
            return True
        return False

    def _create_checkpoint(self) -> SimulatorCheckpoint:
        """Create a simulation checkpoint."""
        if not self._clock or not self._replay:
            return None

        checkpoint = self._replay.get_checkpoint()
        # Update with account lifecycles
        checkpoint = SimulatorCheckpoint(
            **{
                **checkpoint.model_dump(),
                "accounts": tuple(lifecycle.binding for lifecycle in self._lifecycles.values()),
            }
        )
        self._checkpoints.append(checkpoint)
        self._reporter.record_checkpoint()
        return checkpoint

    def pause(self) -> SimulatorCheckpoint:
        """Pause simulation and return checkpoint."""
        if self._clock:
            self._clock.pause()
        return self._create_checkpoint()

    def resume(self) -> None:
        """Resume simulation from pause."""
        if self._clock:
            self._clock.resume()

    def stop(self) -> SimulationResult:
        """Stop simulation and return result."""
        self._running = False
        if self._clock:
            self._clock.stop()
        end_real = datetime.now(UTC)
        self._reporter.set_timing(self._start_time or end_real, end_real)
        report = self._reporter.generate_report()
        return SimulationResult(
            config=self.config,
            report=report,
            checkpoints=self._checkpoints,
            duration_seconds=0,
            success=True,
        )

    def get_progress(self) -> dict[str, Any]:
        """Get current simulation progress."""
        replay_progress = self._replay.get_progress() if self._replay else {}
        return {
            "running": self._running,
            "event_count": self._event_count,
            "replay": replay_progress,
            "accounts": {
                alias: {
                    "stage": lifecycle.current_stage.value,
                    "active": lifecycle.is_active,
                }
                for alias, lifecycle in self._lifecycles.items()
            },
            "checkpoints": len(self._checkpoints),
        }


def run_simulation_from_config(config: SimulatorConfig) -> SimulationResult:
    """Convenience function to run simulation from config."""
    orchestrator = SimulatorOrchestrator(config)
    return orchestrator.run()


def run_simulation_from_scenario(
    scenario: MultiAccountScenario,
    simulator_id: str,
    data_root: Path,
    output_root: Path,
    seed: int = 0,
) -> SimulationResult:
    """Run simulation from a multi-account scenario."""
    config = create_simulator_config_from_scenario(scenario, Identifier(simulator_id), data_root, output_root, seed)
    return run_simulation_from_config(config)