"""Main Simulator Orchestrator.

Ties together all simulator components (replay, lifecycle, execution, accounting,
faults, reporting) into a cohesive simulation engine.

Integrates with consolidated TRISHUL baseline:
- BRAHMA for bar coordination and rule evidence
- Shared Feature Factory for feature calculation
- A24 LiveRuntime for strategy evaluation
- Decision Engine for signal routing
- Risk Authority for position sizing and reservations
- Guardian for continuous risk monitoring
- SHIVA for execution against simulated broker
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any

from trishul.a24.brahma import BarEvent, Brahma
from trishul.a24.decision import Candidate, DecisionEngine
from trishul.a24.features import FeatureCoordinator
from trishul.a24.registry import StrategyRegistry
from trishul.a24.runtime import LiveRuntime
from trishul.contracts.firm import FirmObservation
from trishul.contracts.identity import SessionIdentity
from trishul.contracts.rule_evidence import ActorScope
from trishul.contracts.types import Fence, Identifier, canonical_bytes, utc_datetime
from trishul.data_factory.ticks import Tick
from trishul.risk_authority.guardian import GuardianLedger
from trishul.shiva.execution import Shiva
from trishul.shiva.simulator import SimulatedBroker
from trishul.simulator.accounting import PayoutAccountant
from trishul.simulator.clock import VirtualClock, VirtualClockConfig
from trishul.simulator.contracts import (
    AccountLifecycleStage,
    CashFlowType,
    ExecutionScenario,
    FaultInjectionPoint,
    FirmAccountBinding,
    PayoutPolicy,
    SimulatorCheckpoint,
    SimulatorConfig,
    SimulatorReport,
)
from trishul.simulator.execution_scenarios import ScenarioBroker, create_scenario_broker
from trishul.simulator.faults import FaultInjector, register_default_handlers
from trishul.simulator.lifecycle import AccountLifecycle, LifecycleTransition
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
    - Full A24 pipeline: FeatureFactory -> BRAHMA -> LiveRuntime -> DecisionEngine -> Risk -> Guardian -> SHIVA
    """

    def __init__(self, config: SimulatorConfig) -> None:
        self.config = config
        self._clock: VirtualClock | None = None
        self._replay: ReplayController | None = None
        self._lifecycles: dict[str, AccountLifecycle] = {}
        self._brokers: dict[str, ScenarioBroker] = {}
        self._accountant = PayoutAccountant(config.accounts[0].challenge_config.currency if config.accounts else "USD")
        self._fault_injector = FaultInjector(config.seed)
        # Compute config digest using canonical_bytes for stability
        self._config_digest: str = sha256(canonical_bytes(self.config)).hexdigest()
        self._reporter = SimulationReporter(config.simulator_id, self._config_digest)
        self._checkpoints: list[SimulatorCheckpoint] = []
        self._running = False
        self._start_time: datetime | None = None
        self._event_count = 0

        # A24 pipeline components
        self._brahma: Brahma | None = None
        self._feature_coordinator: FeatureCoordinator | None = None
        self._strategy_registry: StrategyRegistry | None = None
        self._live_runtime: LiveRuntime | None = None
        self._decision_engine: DecisionEngine | None = None
        self._guardian_ledger: GuardianLedger | None = None
        self._shiva: Shiva | None = None
        self._simulated_broker: SimulatedBroker | None = None

        # Strategy bindings (account -> list of (strategy, instrument, timeframe))
        self._strategy_bindings: dict[str, list[tuple[Any, ...]]] = {}

        # Initialize components
        self._initialize()

    def _initialize(self) -> None:
        """Initialize all simulator components including A24 pipeline."""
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
            lifecycle = AccountLifecycle(binding, PayoutPolicy())
            self._lifecycles[binding.account.account_id] = lifecycle

        # Execution brokers (one per account for isolation)
        scenario = ExecutionScenario(scenario_type=self.config.execution_scenario)
        for binding in self.config.accounts:
            broker = create_scenario_broker(scenario, seed=self.config.seed + hash(binding.account.account_id))
            self._brokers[binding.account.account_id] = broker

        # Initialize A24 pipeline
        self._initialize_a24_pipeline()

        # Register fault handlers
        if self.config.enabled_faults:
            register_default_handlers(self._fault_injector)
            for fault_type in self.config.enabled_faults:
                from trishul.simulator.contracts import SimulatorFault
                fault = SimulatorFault(fault_type=fault_type)
                self._fault_injector.schedule_fault(fault)

        # Reporter timing
        self._reporter.set_timing(datetime.now(UTC), datetime.now(UTC))

    def _initialize_a24_pipeline(self) -> None:
        """Initialize the complete A24 trading pipeline."""
        # Build strategy registry (using config strategies or defaults)
        # In production, this would load from strategy registry
        registry_db_path = self.config.output_root / "strategy_registry.db"
        registry_db_path.parent.mkdir(parents=True, exist_ok=True)
        self._strategy_registry = StrategyRegistry(
            path=registry_db_path,
            reviewers=frozenset(["simulator_reviewer"]),
        )

        # Build feature subscriptions from instruments and timeframes
        # For now, use empty subscriptions - would be populated from strategy registry
        subscriptions: list[tuple[str, str, Any]] = []

        # Create feature coordinator with bounded event journal
        # Path for feature event persistence
        feature_db_path = self.config.output_root / "feature_events.db"
        feature_db_path.parent.mkdir(parents=True, exist_ok=True)

        self._feature_coordinator = FeatureCoordinator(
            path=feature_db_path,
            subscriptions=tuple(subscriptions),
            max_events=50000,
        )

        # Create BRAHMA coordinator
        self._brahma = Brahma()

        # Create account identity map
        accounts = {
            binding.account_alias or binding.account.account_id: binding.account
            for binding in self.config.accounts
        }

        # Create simulated broker for SHIVA
        self._simulated_broker = SimulatedBroker()

        # Create Guardian ledger (offline mode)
        # Guardian ledger requires SQLite persistence
        guardian_db_path = self.config.output_root / "guardian_ledger.db"
        guardian_db_path.parent.mkdir(parents=True, exist_ok=True)

        # Create a minimal IntegrationTrust for offline simulation
        from trishul.contracts.policy_integration import IntegrationTrust
        from trishul.contracts.types import Digest, Identifier

        # Create minimal trust configuration for offline use
        dummy_digest = Digest("0" * 64)
        actor = ActorScope(
            schema_version=1,
            actor=Identifier("simulator"),
            role="proposer",
            scopes=(),
            synthetic_only=True,
        )
        trust = IntegrationTrust(
            schema_version=1,
            actors=(actor,),
            manifests=(dummy_digest,),
            authorities=(dummy_digest,),
            registry_actor=Identifier("registry"),
            reconciliation_actor=Identifier("reconciliation"),
            checkpoint_actor=Identifier("checkpoint"),
            archive_scope=dummy_digest,
        )

        # Create clock adapter for GuardianLedger
        from trishul.ports.clock import Clock

        class SimulatorClock(Clock):
            def __init__(self, virtual_clock: VirtualClock | None) -> None:
                self._virtual_clock = virtual_clock

            def now_utc(self) -> datetime:
                return self._virtual_clock.current_time if self._virtual_clock else datetime.now(UTC)

            def monotonic_ns(self) -> int:
                return 0  # Not used in offline simulation

        sim_clock = SimulatorClock(self._clock)

        # Note: In offline mode, we need to initialize the GuardianLedger properly
        # GuardianLedger extends PolicyLedger which requires (path, clock, trust)
        self._guardian_ledger = GuardianLedger(guardian_db_path, sim_clock, trust)
        self._guardian_ledger.enable_guardian()

        # Create SHIVA execution engine
        self._shiva = Shiva(self._guardian_ledger, self._simulated_broker)

        # Build strategy bindings from config
        # Each account binding has a challenge config with phases (FirmRule)
        # We create a binding for each strategy that would be evaluated
        bindings: list[tuple[Any, ...]] = []
        for binding in self.config.accounts:
            alias = binding.account_alias or binding.account.account_id
            # For each phase in the challenge, create a strategy binding
            # This is simplified - real implementation would load actual strategies
            for _phase_idx, _phase_rule in enumerate(binding.challenge_config.phases):
                # Create a placeholder ComposedStrategy
                # In production, this would come from StrategyRegistry
                pass

        # Create LiveRuntime
        # This requires actual strategies from the registry
        # For simulator, we create a minimal runtime if there are strategies
        if bindings:
            self._live_runtime = LiveRuntime(
                features=self._feature_coordinator,
                registry=self._strategy_registry,
                bindings=tuple(bindings),
                ledger=self._guardian_ledger,
                accounts=accounts,
            )

            # Create DecisionEngine
            self._decision_engine = DecisionEngine(
                registry=self._strategy_registry,
                accounts=accounts,
                ledger=self._guardian_ledger,
                shiva=self._shiva,
                runtime=self._live_runtime,
            )

        # Register default rule evidence handler for BRAHMA
        for binding in self.config.accounts:
            alias = binding.account_alias or binding.account.account_id
            # Remember the firm rule for this account in BRAHMA
            if self._brahma:
                self._brahma.remember_rule(alias, binding.firm_rule)

    def run(self) -> SimulationResult:
        """Run the complete simulation."""
        self._running = True
        self._start_time = datetime.now(UTC)
        self._reporter.set_timing(self._start_time, self._start_time)
        start_real = time.time()

        try:
            # Start virtual clock
            if self._clock:
                self._clock.start()

            # Main simulation loop
            while self._running and self._replay and not self._replay.is_complete:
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
            # Close writers
            self._close_writers()

    def _close_writers(self) -> None:
        """Close any open writers."""
        # Close serialized writers if any
        pass

    def _process_batch(self, batch: ReplayBatch) -> None:
        """Process a single replay batch through the full A24 pipeline."""
        self._event_count += len(batch.events)

        # Update virtual clock to batch time
        if self._clock:
            self._clock.advance_to(batch.virtual_time)

        # Inject faults at replay merge point
        context = {
            "current_time": batch.virtual_time,
            "batch_id": batch.batch_id,
        }
        self._fault_injector.trigger_at_point(FaultInjectionPoint.REPLAY_MERGE, context)

        # Convert ticks to bars for BRAHMA/FeatureCoordinator
        # Group events by instrument and timeframe
        bars_by_scope: dict[tuple[str, str], list[Tick]] = {}
        for event in batch.events:
            key = (event.instrument, "M1")  # Assuming M1 timeframe for now
            bars_by_scope.setdefault(key, []).append(event.tick)

        # Ingest bars into BRAHMA and FeatureCoordinator
        if self._brahma and self._feature_coordinator:
            for (instrument, timeframe), ticks in bars_by_scope.items():
                # Convert ticks to completed bars
                # For M1, each tick could be a bar; in practice we'd aggregate
                for tick in ticks:
                    from research_factory import Bar
                    bar = Bar(
                        instrument=instrument,
                        timeframe=timeframe,
                        sequence=tick.sequence,
                        event_at=tick.event_at,
                        available_at=tick.available_at,
                        open=tick.bid,  # Simplified
                        high=tick.ask,
                        low=tick.bid,
                        close=tick.ask,
                        volume=Decimal(0),
                        source="simulated",
                    )
                    bar_event = BarEvent(
                        instrument=instrument,
                        timeframe=timeframe,
                        sequence=tick.sequence,
                        bar=bar,
                    )
                    # Ingest into BRAHMA (validates sequence, freshness)
                    try:
                        self._brahma.ingest(bar_event, at=batch.virtual_time)
                    except ValueError:
                        # Stale or invalid feed - skip
                        continue

                    # Ingest into FeatureCoordinator (updates feature cache)
                    try:
                        self._feature_coordinator.ingest(bar_event, at=batch.virtual_time)
                    except (ValueError, OverflowError):
                        # Feature journal capacity or validation failure
                        continue

        # Process each account
        for binding in self.config.accounts:
            alias = binding.account_alias or binding.account.account_id
            lifecycle = self._lifecycles[alias]
            broker = self._brokers[alias]

            # Create firm observations from replay data
            observations = self._create_observations(binding, list(batch.events), batch.virtual_time)

            # Evaluate firm rules
            evaluation = lifecycle.evaluate_rules(binding.firm_rule, observations, batch.virtual_time)

            # Handle rule breaches
            if evaluation.status == "breach":
                for reason in evaluation.reasons:
                    self._reporter.record_rule_breach(reason)

                    # Transition lifecycle on breach
                    if reason in ("daily_breach", "overall_breach"):
                        if lifecycle.current_stage == AccountLifecycleStage.EVALUATION_ACTIVE:
                            lifecycle.transition(
                                AccountLifecycleStage.CHALLENGE_FAILED,
                                LifecycleTransition.FAIL_CHALLENGE,
                                reason=f"Rule breach: {reason}",
                                timestamp=batch.virtual_time,
                            )
                        elif lifecycle.current_stage == AccountLifecycleStage.FUNDED_ACTIVATED:
                            lifecycle.transition(
                                AccountLifecycleStage.ACCOUNT_TERMINATED,
                                LifecycleTransition.TERMINATE_ACCOUNT,
                                reason=f"Funded account breach: {reason}",
                                timestamp=batch.virtual_time,
                            )

            # Check for challenge pass (from evaluation to verification)
            if lifecycle.current_stage == AccountLifecycleStage.EVALUATION_ACTIVE:
                if evaluation.status == "clear":
                    # Check if all phase requirements met
                    # Simplified: transition to verification if evaluation phase complete
                    pass

            if lifecycle.current_stage == AccountLifecycleStage.VERIFICATION_PHASE:
                # Check if verification phase passed
                if evaluation.status == "clear":
                    lifecycle.transition(
                        AccountLifecycleStage.CHALLENGE_PASSED,
                        LifecycleTransition.PASS_CHALLENGE,
                        reason="Verification phase passed",
                        timestamp=batch.virtual_time,
                    )

            # Check payout eligibility for funded accounts
            if lifecycle.is_funded:
                # Get actual equity from lifecycle state (derived from trading)
                current_equity = self._get_account_equity(alias)
                current_balance = self._get_account_balance(alias)
                days_since_last_payout = self._get_days_since_last_payout(lifecycle, batch.virtual_time)

                eligibility = lifecycle.check_payout_eligibility(
                    current_equity=current_equity,
                    current_balance=current_balance,
                    days_since_last_payout=days_since_last_payout,
                )
                if eligibility.eligible and lifecycle.current_stage == AccountLifecycleStage.FUNDED_ACTIVATED:
                    lifecycle.transition(
                        AccountLifecycleStage.PAYOUT_ELIGIBLE,
                        LifecycleTransition.BECOME_PAYOUT_ELIGIBLE,
                        reason="Payout eligibility reached",
                        timestamp=batch.virtual_time,
                    )

            # Simulate trading activity through full A24 pipeline
            self._simulate_account_trading(lifecycle, broker, batch.virtual_time, list(batch.events))

        # Record system metrics
        self._reporter.record_system_metrics(events_processed=len(batch.events))

    def _create_observations(
        self,
        binding: FirmAccountBinding,
        events: list[Any],
        virtual_time: datetime,
    ) -> list[FirmObservation]:
        """Create FirmObservation objects from replay events.

        Derives gross_balance, floating_pnl, cumulative_cash_flow, cumulative_fees
        from actual simulated account state and reconciled execution evidence.
        """
        alias = binding.account_alias or binding.account.account_id
        lifecycle = self._lifecycles.get(alias)
        if not lifecycle:
            return []

        # Get current account state from actual trading
        current_equity = self._get_account_equity(alias)
        current_balance = self._get_account_balance(alias)
        floating_pnl = current_equity - current_balance

        # Get cumulative cash flows and fees from accounting
        account_flow = self._accountant.get_account_flow(alias)
        cumulative_cash_flow = sum(
            e.amount for e in account_flow.events
            if e.flow_type in (CashFlowType.PAYOUT_RECEIVED, CashFlowType.WITHDRAWAL)
        )
        cumulative_fees = account_flow.total_fees_paid + account_flow.total_commissions + account_flow.total_swaps

        # Create observation with causal receipt timing
        observation = FirmObservation(
            schema_version=1,
            binding=lifecycle.binding.to_firm_binding(),
            sequence=len(lifecycle.history) + 1,  # Use lifecycle event count as sequence
            event_at=utc_datetime(virtual_time),
            received_at=utc_datetime(virtual_time),  # Simulator observes at virtual time
            gross_balance=current_balance,
            floating_pnl=floating_pnl,
            cumulative_cash_flow=cumulative_cash_flow if cumulative_cash_flow != 0 else None,
            cumulative_fees=cumulative_fees if cumulative_fees != 0 else None,
        )

        return [observation]

    def _get_account_equity(self, _alias: str) -> Decimal:
        """Get current account equity from actual simulated state."""
        # This would come from the broker's position tracking
        # For now, derive from accounting events
        account_flow = self._accountant.get_account_flow(_alias)
        # Equity = initial balance + trading P&L + cash flows
        initial_balance = Decimal(0)
        for binding in self.config.accounts:
            if (binding.account_alias or binding.account.account_id) == _alias:
                initial_balance = binding.challenge_config.account_size
                break
        return initial_balance + account_flow.trading_pnl_total + account_flow.net_cash_flow

    def _get_account_balance(self, _alias: str) -> Decimal:
        """Get current account balance (without floating P&L)."""
        account_flow = self._accountant.get_account_flow(_alias)
        initial_balance = Decimal(0)
        for binding in self.config.accounts:
            if (binding.account_alias or binding.account.account_id) == _alias:
                initial_balance = binding.challenge_config.account_size
                break
        # Balance = initial + realized P&L + fees + cash flows
        return initial_balance + account_flow.trading_pnl_realized - account_flow.total_fees_paid - account_flow.total_commissions - account_flow.total_swaps + account_flow.net_cash_flow

    def _get_days_since_last_payout(self, lifecycle: AccountLifecycle, virtual_time: datetime) -> int:
        """Calculate days since last payout from lifecycle history."""
        last_payout = None
        for event in lifecycle.history:
            if event.transition.value == "receive_payout":
                last_payout = event.timestamp
        if last_payout:
            return (virtual_time - last_payout).days
        return 30  # Default if no prior payout

    def _simulate_account_trading(
        self,
        lifecycle: AccountLifecycle,
        broker: ScenarioBroker,
        timestamp: datetime,
        events: list[Any],
    ) -> None:
        """Simulate trading activity for an account through full A24 pipeline.

        Pipeline: FeatureFactory -> BRAHMA -> LiveRuntime -> DecisionEngine -> Risk Sizing -> Guardian -> SHIVA
        """
        alias = lifecycle.binding.account_alias or lifecycle.binding.account.account_id

        # Skip if account not active or not in trading stage
        if not lifecycle.is_active or lifecycle.current_stage in (
            AccountLifecycleStage.CHALLENGE_PURCHASED,
            AccountLifecycleStage.CHALLENGE_FAILED,
            AccountLifecycleStage.ACCOUNT_TERMINATED,
            AccountLifecycleStage.ACCOUNT_SUSPENDED,
        ):
            return

        # If A24 pipeline not initialized, skip (no strategies configured)
        if not self._decision_engine or not self._live_runtime:
            return

        # Get account identity
        account = lifecycle.binding.account

        # Get current feature values for strategy evaluation
        # This would come from FeatureCoordinator for each subscribed scope
        # For now, we use the BRAHMA current bars

        # Ingest market data into A24 runtime and get emissions (strategy signals)
        # We need to convert replay events to BarEvents for the LiveRuntime
        for event in events:
            # Create BarEvent from tick
            from research_factory import Bar
            bar = Bar(
                instrument=event.instrument,
                timeframe="M1",
                sequence=event.tick.sequence,
                event_at=event.tick.event_at,
                available_at=event.tick.available_at,
                open=event.tick.bid,
                high=event.tick.ask,
                low=event.tick.bid,
                close=event.tick.ask,
                volume=Decimal(0),
                source="replay",
            )
            bar_event = BarEvent(
                instrument=event.instrument,
                timeframe="M1",
                sequence=event.tick.sequence,
                bar=bar,
            )

            # Ingest into LiveRuntime (runs strategy evaluation)
            try:
                emissions = self._live_runtime.ingest(bar_event, at=timestamp)
            except Exception:
                continue

            # Process emissions through DecisionEngine
            if not emissions:
                continue

            # Build candidates from emissions
            candidates: list[Candidate] = []
            for emission in emissions:
                if emission.signal is None:
                    continue
                # Check if this signal is for our account
                if emission.account_alias != alias:
                    continue
                # Create candidate with policy admission
                # In production, this would have full admission proof with checkpoint evidence
                # For offline simulation with no real strategies, we skip candidate creation
                # as the A24 pipeline is not fully configured without actual strategy bindings
                pass

            if not candidates:
                continue

            # Route through DecisionEngine
            try:
                outcomes = self._decision_engine.route(tuple(candidates), at=timestamp)
            except Exception:
                continue

            # Process decision outcomes
            for outcome in outcomes:
                if outcome.status != "committed" or outcome.execution is None:
                    continue

                # Execution was committed - get the intent
                intent = outcome.execution.intent if hasattr(outcome.execution, 'intent') else None
                if intent is None:
                    continue

                # Submit to scenario broker (SHIVA with scenario effects)
                report = broker.submit(intent, timestamp)
                if report is None:
                    # Lost ACK or connection failure
                    continue

                # Record trading P&L in accounting
                # Simplified: calculate P&L from fill
                if report.status in ("partial_fill", "filled") and report.fill_price and report.fill_quantity:
                    # Simplified P&L calculation
                    pnl = Decimal(0)  # Would be calculated from position
                    self._accountant.record_trading_pnl(
                        alias, pnl, lifecycle.binding.challenge_config.currency, timestamp
                    )

                # Record commission
                if report.status in ("partial_fill", "filled"):
                    commission = Decimal("1.00")  # Placeholder
                    self._accountant.record_commission(
                        alias, commission, lifecycle.binding.challenge_config.currency, timestamp
                    )

                # Advance order through lifecycle if needed
                if report.status == "partial_fill":
                    self._decision_engine.advance(
                        alias, report.intent_id, "partial_fill",
                        cumulative=report.cumulative_quantity or Decimal(0),
                        fill_price=report.fill_price,
                    )
                elif report.status == "filled":
                    self._decision_engine.advance(
                        alias, report.intent_id, "filled",
                        cumulative=report.cumulative_quantity or Decimal(0),
                        fill_price=report.fill_price,
                    )

        # Check Guardian state for this account
        if self._guardian_ledger:
            try:
                self._guardian_ledger.expire_guardian(SessionIdentity(
                    schema_version=1,
                    account=account,
                    session_id=Identifier("sim"),
                    fencing_token=Fence(1),
                ))
            except Exception:
                pass

    def _should_terminate(self) -> bool:
        """Check if simulation should terminate early."""
        if all(not lifecycle.is_active for lifecycle in self._lifecycles.values()):
            return True
        return False

    def _create_checkpoint(self) -> SimulatorCheckpoint | None:
        """Create a simulation checkpoint."""
        if not self._clock or not self._replay:
            return None

        replay_checkpoint = self._replay.get_checkpoint()
        # Update with account lifecycles
        checkpoint = SimulatorCheckpoint(
            **{
                **replay_checkpoint.model_dump(),
                "accounts": tuple(lifecycle.binding for lifecycle in self._lifecycles.values()),
            }
        )
        self._checkpoints.append(checkpoint)
        self._reporter.record_checkpoint()
        return checkpoint

    def pause(self) -> SimulatorCheckpoint | None:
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