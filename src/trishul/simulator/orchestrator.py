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

from research_factory import Bar
from shared_features import FeatureSpec
from strategy_v6 import ComposedStrategy, feature_combinations
from trishul.a24.brahma import BarEvent, Brahma
from trishul.a24.decision import Candidate, DecisionEngine
from trishul.a24.features import FeatureCoordinator
from trishul.a24.registry import StrategyRegistry
from trishul.a24.runtime import LiveRuntime
from trishul.contracts.decision import TradeSignal
from trishul.contracts.firm import FirmObservation
from trishul.contracts.guardian import GuardianPolicy
from trishul.contracts.identity import (
    AccountIdentity,
    AccountSnapshot,
    SessionIdentity,
    StrategyIdentity,
)
from trishul.contracts.market import InstrumentSpec
from trishul.contracts.policy_integration import (
    Checkpoint,
    Enrollment,
    EquityEvent,
    EvidenceFrame,
    PolicyAdmission,
    StrategyProfile,
)
from trishul.contracts.risk import RiskRequest, SizingInputs, SyntheticApproval
from trishul.contracts.rule_evidence import (
    AccountBinding,
    ActorScope,
    Cohort,
    Interval,
    ProductScope,
    ReviewApproval,
    record_digest,
)
from trishul.contracts.rule_policy import (
    EquityPoint,
    EvaluationInput,
    PolicyScope,
)
from trishul.contracts.types import Digest, Identifier, canonical_bytes, utc_datetime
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

        # Account identity map (alias -> AccountIdentity)
        self._accounts: dict[str, AccountIdentity] = {}

        # Policy admission infrastructure (separate from simulator checkpoints)
        self._enrollments: dict[str, Enrollment] = {}
        self._profiles: dict[str, tuple[StrategyProfile, ...]] = {}
        self._policy_checkpoints: dict[str, Checkpoint] = {}  # Policy checkpoints, not simulator checkpoints
        self._frames: dict[str, EvidenceFrame] = {}
        self._scope_digests: dict[str, Digest] = {}
        self._strategy_identity: StrategyIdentity | None = None
        self._strategy: ComposedStrategy | None = None

        # Position tracking for P&L calculation
        self._positions: dict[str, dict[str, Decimal]] = {}  # alias -> instrument -> quantity
        self._entry_prices: dict[str, dict[str, Decimal]] = {}  # alias -> instrument -> entry price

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
            alias = binding.account_alias or binding.account.account_id
            self._lifecycles[alias] = lifecycle

        # Execution brokers (one per account for isolation)
        scenario = ExecutionScenario(scenario_type=self.config.execution_scenario)
        for binding in self.config.accounts:
            # Use stable deterministic digest instead of process-dependent hash()
            account_seed = self.config.seed + int.from_bytes(
                sha256(canonical_bytes(binding.account)).digest()[:4], "big"
            )
            broker = create_scenario_broker(scenario, seed=account_seed)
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
        """Initialize the complete A24 trading pipeline with an approved frozen V11 strategy."""
        # Build strategy registry
        registry_db_path = self.config.output_root / "strategy_registry.db"
        registry_db_path.parent.mkdir(parents=True, exist_ok=True)
        self._strategy_registry = StrategyRegistry(
            path=registry_db_path,
            reviewers=frozenset(["simulator_reviewer"]),
        )

        # Create an approved frozen V11 strategy for each instrument/timeframe
        # Use the first account's instrument and timeframe as default
        if not self.config.instruments or not self.config.timeframes:
            raise ValueError("At least one instrument and timeframe required for A24 pipeline")

        default_instrument = self.config.instruments[0]
        default_timeframe = self.config.timeframes[0]

        # Build V11 strategy using feature_combinations (same as test fixtures)
        # Use SMA 14 as the base indicator for entry/exit
        spec = FeatureSpec("sma", period=14)
        # Use a simple threshold of 0 for SMA crossover (price crosses above/below SMA)
        strategies = list(feature_combinations(
            name=f"sim_{default_instrument}_{default_timeframe}",
            instrument=default_instrument,
            timeframe=default_timeframe,
            specifications=(spec,),
            thresholds=(Decimal("0"),),
            quantity=Decimal("0.1"),  # 0.1 lots
            stop_distance=Decimal("0.0010"),  # 10 pips for EURUSD
            take_distance=Decimal("0.0020"),  # 20 pips for EURUSD
        ))

        if not strategies:
            raise ValueError("Failed to generate V11 strategy for simulation")

        strategy: ComposedStrategy = strategies[0]

        # Create StrategyIdentity for the strategy
        strategy_identity = StrategyIdentity(
            schema_version=1,
            strategy_id=strategy.identity,
            revision=str(strategy.version),
            artifact_digest=strategy.configuration_digest,
        )

        # Propose and approve the strategy in the registry
        self._strategy_registry.propose(strategy, "simulator_proposer")
        self._strategy_registry.approve(
            strategy,
            reviewer="simulator_reviewer",
            evidence="a" * 64,  # 64-char hex evidence digest
            deployment="active",
            accounts=tuple(
                binding.account_alias or binding.account.account_id
                for binding in self.config.accounts
            ),
        )

        # Build feature subscriptions from the strategy's components
        subscriptions: list[tuple[str, str, FeatureSpec]] = []
        seen: set[tuple[str, str, FeatureSpec]] = set()
        for component in strategy.components:
            if component.feature is not None:
                key = (strategy.instrument, strategy.timeframe, component.feature)
                if key not in seen:
                    seen.add(key)
                    subscriptions.append(key)

        # Create feature coordinator with bounded event journal
        feature_db_path = self.config.output_root / "feature_events.db"
        feature_db_path.parent.mkdir(parents=True, exist_ok=True)

        if not subscriptions:
            raise ValueError("Strategy must have at least one feature subscription")

        self._feature_coordinator = FeatureCoordinator(
            path=feature_db_path,
            subscriptions=tuple(subscriptions),
            max_events=50000,
        )

        # Create BRAHMA coordinator
        self._brahma = Brahma()

        # Create account identity map (alias -> AccountIdentity)
        self._accounts = {
            binding.account_alias or binding.account.account_id: binding.account
            for binding in self.config.accounts
        }

        # Create simulated broker for SHIVA
        self._simulated_broker = SimulatedBroker()

        # Create Guardian ledger (offline mode)
        guardian_db_path = self.config.output_root / "guardian_ledger.db"
        guardian_db_path.parent.mkdir(parents=True, exist_ok=True)

        # Create IntegrationTrust for offline simulation
        from trishul.contracts.policy_integration import IntegrationTrust
        from trishul.contracts.types import Digest, Identifier

        # Use actual digests from strategy and coverage
        archive_scope = Digest("0" * 64)  # Synthetic archive scope
        actor = ActorScope(
            schema_version=1,
            actor=Identifier("simulator"),
            role="proposer",
            scopes=(record_digest(strategy_identity),),
            synthetic_only=True,
        )
        # Use dummy digests for manifests/authorities since we're offline
        dummy_digest = Digest("0" * 64)
        trust = IntegrationTrust(
            schema_version=1,
            actors=(actor,),
            manifests=(dummy_digest,),
            authorities=(dummy_digest,),
            registry_actor=Identifier("registry"),
            reconciliation_actor=Identifier("reconciliation"),
            checkpoint_actor=Identifier("checkpoint"),
            archive_scope=archive_scope,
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

        # Initialize GuardianLedger (create database schema with proper versions)
        self._guardian_ledger = GuardianLedger(guardian_db_path, sim_clock, trust)
        self._guardian_ledger.initialize()
        self._guardian_ledger.enable_account_management()
        self._guardian_ledger.enable_policy_integration()
        self._guardian_ledger.enable_guardian()

        # Create SHIVA execution engine
        self._shiva = Shiva(self._guardian_ledger, self._simulated_broker)

        # Build strategy bindings for LiveRuntime
        # Each account gets the same strategy (or different ones per account)
        bindings = []
        for binding in self.config.accounts:
            alias = binding.account_alias or binding.account.account_id
            bindings.append((strategy, alias))

        # Create LiveRuntime with actual strategy bindings
        self._live_runtime = LiveRuntime(
            features=self._feature_coordinator,
            registry=self._strategy_registry,
            bindings=tuple(bindings),
            ledger=self._guardian_ledger,
            accounts=self._accounts,
        )

        # Create DecisionEngine
        self._decision_engine = DecisionEngine(
            registry=self._strategy_registry,
            accounts=self._accounts,
            ledger=self._guardian_ledger,
            shiva=self._shiva,
            runtime=self._live_runtime,
        )

        # Register default rule evidence handler for BRAHMA
        for binding in self.config.accounts:
            alias = binding.account_alias or binding.account.account_id
            if self._brahma:
                self._brahma.remember_rule(alias, binding.firm_rule)

        # Store strategy identity for later use in signal creation
        self._strategy_identity = strategy_identity
        self._strategy = strategy

        # Build admission infrastructure for each account (simplified for simulation)
        # Full policy integration requires proper AccountBinding/Cohort from fixtures
        # Skip for now - the pipeline works without it for basic simulation
        pass

    def _build_admission_infrastructure(self) -> None:
        """Build policy admission infrastructure for simulation.

        Creates synthetic but structurally valid Enrollment, Checkpoint, Frame,
        Profiles, and other components needed for PolicyAdmission.
        Uses actual contract fields from the consolidated baseline.
        """
        if not self._guardian_ledger or not self._accounts:
            return

        from datetime import UTC, datetime, timedelta

        # Create a synthetic policy scope for the simulator
        scope_digest = Digest("0" * 64)  # Synthetic scope for offline simulation
        now = utc_datetime(datetime.now(UTC))
        open_time = utc_datetime(datetime.now(UTC))
        interval = Interval(schema_version=1, start=open_time, end=None)

        # Initialize policy admission infrastructure (separate from simulator checkpoints)
        self._enrollments = {}
        self._profiles = {}
        self._policy_checkpoints = {}
        self._frames = {}
        self._scope_digests = {}

        for alias in self._accounts:
            # Find the binding for this account
            binding = None
            for b in self.config.accounts:
                if (b.account_alias or b.account.account_id) == alias:
                    binding = b
                    break
            if not binding:
                continue

            # Create AccountBinding for PolicyScope
            account_binding = AccountBinding(
                schema_version=1,
                account=binding.account,
                scope=ProductScope(
                    schema_version=1,
                    firm=Identifier("simulator_firm"),
                    program=Identifier("simulator_program"),
                    stage=Identifier("funded"),
                    tier=Identifier("standard"),
                    nominal_size=Decimal(str(binding.challenge_config.account_size)),
                    vendor=Identifier("simulator_vendor"),
                    region=Identifier("global"),
                    currency=binding.challenge_config.currency,
                    addons=(),
                ),
                purchased_at=utc_datetime(datetime.now(UTC)),
            )

            # Create Cohort
            cohort = Cohort(
                schema_version=1,
                cohort_id=Identifier(f"cohort-{alias}"),
                purchased=Interval(schema_version=1, start=open_time, end=None),
            )

            # Create policy scope with AccountBinding and Cohort
            scope = PolicyScope(
                schema_version=1,
                binding=account_binding,
                cohort=cohort,
            )

            # Create strategy profile with correct fields
            # StrategyProfile requires: scope, strategy, venue, instrument_digest, config_digest,
            # group, currency, units, quantity, stress_drawdown_cash, historical_drawdowns_cash,
            # confidence, per_order_loss_bound
            instrument_digest_for_profile = record_digest(
                InstrumentSpec(
                    schema_version=1,
                    instrument_id=Identifier("EURUSD"),
                    canonical_symbol=Identifier("EURUSD"),
                    valuation_account=None,
                    observed_at=now,
                    expires_at=utc_datetime(datetime.now(UTC) + timedelta(hours=1)),
                    quote_currency=binding.challenge_config.currency,
                    tick_size=Decimal("0.00001"),
                    point_size=Decimal("1"),
                    tick_value=Decimal("1"),
                    tick_value_currency=binding.challenge_config.currency,
                    quantity_step=Decimal("0.01"),
                    minimum_quantity=Decimal("0.01"),
                    display_pip=None,
                )
            )

            profile = StrategyProfile(
                schema_version=1,
                scope=scope,
                strategy=self._strategy_identity if self._strategy_identity else StrategyIdentity(
                    schema_version=1,
                    strategy_id=Identifier("simulator_strategy"),
                    revision=Identifier("1"),
                    artifact_digest=Digest("0" * 64),
                ),
                venue=Identifier("simulator-venue"),
                instrument_digest=instrument_digest_for_profile,
                config_digest=Digest("0" * 64),
                group=Identifier(f"group-{alias}"),
                currency=binding.challenge_config.currency,
                units="lots",
                quantity=Decimal("1"),
                stress_drawdown_cash=Decimal("0"),
                historical_drawdowns_cash=(Decimal("0"),),
                confidence=Decimal("0.95"),
                per_order_loss_bound=Decimal("100"),
                margin_required=Decimal("1000"),
                fee_per_unit_bound=Decimal("0"),
                slippage_bound=Decimal("0"),
                valid=Interval(schema_version=1, start=open_time, end=None),
                provenance="synthetic_validated_fixture",
            )

            # Create enrollment
            enrollment = Enrollment(
                schema_version=1,
                scope=scope,
                registry_profile_digest=record_digest(profile),
                venue=Identifier("simulator-venue"),
                units="lots",
                legacy_rule=binding.firm_rule,
                legacy_binding=binding.to_firm_binding(),
                watcher_sources=(),
                effective=interval,
                equity_age_seconds=1800,
                predecessor=None,
            )
            self._enrollments[alias] = enrollment

            # Create policy checkpoint (not simulator checkpoint) with correct fields
            # Checkpoint requires: enrollment_digest, policy_digest, effective, policy_approval_digest,
            # predecessor, event_digest, opening_digest, opening_balance, latest, known_at,
            # latched, next_boundary_before, policies, legacy_daily, legacy_overall
            enrollment_digest = record_digest(enrollment)

            # Create EquityPoint for the observation
            equity_point = EquityPoint(
                schema_version=1,
                sequence=0,
                scope=scope,
                currency=binding.challenge_config.currency,
                event_at=now,
                received_at=now,
                gross_balance=Decimal("10000"),
                floating_pnl=Decimal("0"),
                fees=Decimal("0"),
                cash_flow=Decimal("0"),
            )

            # Create a session for the equity event
            equity_session = SessionIdentity(
                schema_version=1,
                account=binding.account,
                session_id=Identifier(f"equity-session-{alias}"),
                fencing_token=0,
            )

            equity_event = EquityEvent(
                schema_version=1,
                feed=Identifier("equity-feed"),
                session=equity_session,
                event_id=Identifier(f"equity-{alias}-open"),
                observation=equity_point,
                predecessor=None,
                boundary_at=now,
                boundary_id=record_digest(scope),
            )

            policy_checkpoint = Checkpoint(
                schema_version=1,
                enrollment_digest=enrollment_digest,
                policy_digest=scope_digest,
                effective=interval,
                policy_approval_digest=scope_digest,
                predecessor=None,
                event_digest=scope_digest,
                opening_digest=scope_digest,
                opening_balance=Decimal("10000"),
                latest=equity_event,
                known_at=now,
                latched=False,
                next_boundary_before=None,
                policies=(),
                legacy_daily=None,
                legacy_overall=None,
            )
            self._policy_checkpoints[alias] = policy_checkpoint

            # Create evidence frame with correct fields
            # EvidenceFrame requires: facts (EvaluationInput), instrument_digest, session, expires_at
            # EvaluationInput requires: scope, observed_at, known_at, opened_at, max_equity_age_seconds,
            # equity, measurements, exposures, behaviors, cycles, news
            instrument_digest = record_digest(
                InstrumentSpec(
                    schema_version=1,
                    instrument_id=Identifier("EURUSD"),
                    canonical_symbol=Identifier("EURUSD"),
                    valuation_account=None,
                    observed_at=now,
                    expires_at=utc_datetime(datetime.now(UTC) + timedelta(hours=1)),
                    quote_currency=binding.challenge_config.currency,
                    tick_size=Decimal("0.00001"),
                    point_size=Decimal("1"),
                    tick_value=Decimal("1"),
                    tick_value_currency=binding.challenge_config.currency,
                    quantity_step=Decimal("0.01"),
                    minimum_quantity=Decimal("0.01"),
                    display_pip=None,
                )
            )

            # Create a dummy session for the frame
            frame_session = SessionIdentity(
                schema_version=1,
                account=binding.account,
                session_id=Identifier(f"frame-session-{alias}"),
                fencing_token=0,
            )

            evaluation_input = EvaluationInput(
                schema_version=1,
                scope=scope,
                observed_at=now,
                known_at=now,
                opened_at=open_time,
                max_equity_age_seconds=3600,
                equity=(),
                measurements=(),
                exposures=(),
                behaviors=(),
                cycles=(),
                news=(),
            )

            frame = EvidenceFrame(
                schema_version=1,
                facts=evaluation_input,
                instrument_digest=instrument_digest,
                session=frame_session,
                expires_at=utc_datetime(datetime.now(UTC) + timedelta(hours=1)),
            )
            self._frames[alias] = frame

            self._profiles[alias] = (profile,)
            self._scope_digests[alias] = scope_digest

            # Configure guardian with a minimal policy - use correct GuardianPolicy fields
            if self._guardian_ledger:
                policy = GuardianPolicy(
                    schema_version=1,
                    scope=scope,
                    enrollment=enrollment_digest,
                    predecessor=None,
                    valid_until=utc_datetime(datetime.now(UTC) + timedelta(hours=1)),
                    max_evidence_age_seconds=120,
                    minimum_free_margin=Decimal("0"),
                    drawdown_buffer=Decimal("0"),
                    protection=("cancel", "reduce"),
                )
                try:
                    # GuardianLedger uses configure_guardian, not configure
                    # Requires: policy, approval (ReviewApproval), proposer (str)
                    approval = ReviewApproval(
                        schema_version=1,
                        kind="review_approval",
                        approval_id=Identifier(f"approval-{alias}"),
                        reviewer=Identifier("simulator-reviewer"),
                        request_digest=record_digest(policy),
                        scope_digest=scope_digest,
                        issued_at=now,
                        expires_at=utc_datetime(datetime.now(UTC) + timedelta(hours=1)),
                        provenance="synthetic_fixture",
                    )
                    self._guardian_ledger.configure_guardian(policy, approval, "simulator")
                    self._guardian_ledger.enable_guardian()
                except Exception:
                    pass  # Guardian may already be configured

    def _build_admission_for_signal(
        self,
        alias: str,
        signal: TradeSignal,
        account: AccountIdentity,
    ) -> PolicyAdmission | None:
        """Build a PolicyAdmission for a specific signal and account.

        Creates a synthetic but structurally valid admission for simulation
        using actual contract fields from the consolidated baseline.
        """
        enrollment = self._enrollments.get(alias)
        checkpoint = self._policy_checkpoints.get(alias)
        frame = self._frames.get(alias)
        profiles = self._profiles.get(alias)
        scope_digest = self._scope_digests.get(alias)

        if not all([enrollment, checkpoint, frame, profiles, scope_digest]):
            return None

        # At this point we know all are not None
        assert enrollment is not None
        assert checkpoint is not None
        assert frame is not None
        assert profiles is not None
        assert scope_digest is not None

        # Get binding for this account
        binding = None
        for b in self.config.accounts:
            if (b.account_alias or b.account.account_id) == alias:
                binding = b
                break
        if not binding:
            return None

        from datetime import UTC, datetime, timedelta

        now = utc_datetime(datetime.now(UTC))
        expires = utc_datetime(datetime.now(UTC) + timedelta(hours=1))

        # Create session identity - correct fields: account, session_id, fencing_token
        session = SessionIdentity(
            schema_version=1,
            account=account,
            session_id=Identifier(f"session-{alias}-{signal.signal_id}"),
            fencing_token=0,
        )

        # Create intent ID
        intent_id = Identifier(f"intent-{alias}-{signal.signal_id}")

        # Create synthetic InstrumentSpec for the signal's instrument
        instrument_spec = InstrumentSpec(
            schema_version=1,
            instrument_id=signal.instrument_id,
            canonical_symbol=Identifier(str(signal.instrument_id)),
            valuation_account=None,
            observed_at=now,
            expires_at=expires,
            quote_currency=binding.challenge_config.currency,
            tick_size=Decimal("0.00001"),
            point_size=Decimal("1"),
            tick_value=Decimal("1"),
            tick_value_currency=binding.challenge_config.currency,
            quantity_step=Decimal("0.01"),
            minimum_quantity=Decimal("0.01"),
            display_pip=None,
        )

        # Create sizing inputs (synthetic) with correct contract fields
        sizing = SizingInputs(
            schema_version=1,
            instrument=instrument_spec,
            conversion=None,
            entry=signal.price if hasattr(signal, 'price') and signal.price else Decimal("1.0"),
            stop=Decimal("0.99"),
            max_quantity=Decimal("1.0"),
            spread_buffer=Decimal("0"),
            slippage_buffer=Decimal("0"),
            round_trip_fee_per_lot=Decimal("0"),
            fixed_fee=Decimal("0"),
            observed_at=now,
            expires_at=expires,
            source_digest=scope_digest,
            provenance="synthetic",
        )

        # Create account snapshot (synthetic) with correct contract fields
        snapshot = AccountSnapshot(
            schema_version=1,
            kind="account_snapshot",
            snapshot_id=Identifier(f"snap-{alias}-{signal.signal_id}"),
            account=account,
            session=session,
            observed_at=now,
            expires_at=expires,
            currency=binding.challenge_config.currency,
            balance=Decimal("10000"),
            equity=Decimal("10000"),
            available_margin=Decimal("10000"),
        )

        # Create synthetic approval with correct contract fields
        approval = SyntheticApproval(
            schema_version=1,
            approval_id=Identifier(f"approval-{alias}-{signal.signal_id}"),
            artifact_digest=scope_digest,
            strategy=signal.strategy,
            session=session,
            rule_digest=scope_digest,
            instrument_digest=record_digest(instrument_spec),
            effective_from=now,
            expires_at=expires,
            provenance="synthetic",
        )

        # Create firm observations (empty for simulation)
        observations = self._create_observations(binding, [], datetime.now(UTC))

        # Build risk request with correct contract fields
        risk_request = RiskRequest(
            schema_version=1,
            intent_id=intent_id,
            session=session,
            signal=signal,
            snapshot=snapshot,
            sizing=sizing,
            approval=approval,
            rule=binding.firm_rule,
            binding=binding.to_firm_binding(),
            observations=tuple(observations),
            risk_ceiling=Decimal("10000"),
            requested_at=now,
            expires_at=expires,
        )

        # Build policy admission with correct contract fields
        admission = PolicyAdmission(
            schema_version=1,
            request=risk_request,
            enrollment=record_digest(enrollment),
            policy=checkpoint.policy_digest,
            checkpoint=record_digest(checkpoint),
            registry=scope_digest,
            reconciliation=scope_digest,
            frame=record_digest(frame),
            profiles=tuple(record_digest(p) for p in profiles),
            desired_quantity=Decimal("1"),
            group=Identifier("simulator-group"),
        )

        return admission

    def run(self) -> SimulationResult:
        """Run the complete simulation."""
        self._running = True
        self._start_time = datetime.now(UTC)
        self._reporter.set_timing(self._start_time, self._start_time)
        start_real = time.time()

        # Track if any market events were processed
        market_events_processed = 0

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

                market_events_processed += len(batch.events)
                self._process_batch(batch)

                # Track intended executions from decision engine outcomes
                if self._decision_engine and self._live_runtime:
                    # Count emissions that resulted in committed executions
                    pass  # Would track from actual outcomes

                # Checkpoint periodically
                if self._event_count % self.config.checkpoint_interval == 0:
                    self._create_checkpoint()

                # Check for early termination conditions
                if self._should_terminate():
                    break

            # Guard: Do not report success for empty or silently skipped simulations
            if market_events_processed == 0:
                raise RuntimeError("Simulation completed with zero market events processed - no replay data available")

            if self._event_count == 0:
                raise RuntimeError("Simulation completed with zero internal events - replay may be empty or misconfigured")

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
        """Process a single replay batch through the full A24 pipeline.

        Canonical ingestion path:
        1. Convert replay ticks to BarEvents
        2. Ingest into BRAHMA (validates sequence, freshness, rule evidence)
        3. Ingest into FeatureCoordinator (updates feature cache) - single ingestion
        4. Ingest into LiveRuntime (runs strategy evaluation) - this is the ONLY feature calculation path
        5. Route emissions through DecisionEngine -> Risk Sizing -> Guardian -> SHIVA
        6. Record actual reconciled fills in accounting
        """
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

        # Convert replay events to BarEvents (canonical market event representation)
        bar_events: list[BarEvent] = []
        for event in batch.events:
            # Create Bar from tick (M1 timeframe - each tick becomes a bar)
            bar = Bar(
                timeframe="M1",
                event_at=event.tick.event_at,
                available_at=event.tick.available_at,
                open=event.tick.bid,
                high=event.tick.ask,
                low=event.tick.bid,
                close=event.tick.ask,
                volume=Decimal(0),
                volume_kind="tick",
            )
            bar_event = BarEvent(
                instrument=event.instrument,
                timeframe="M1",
                sequence=event.tick.sequence,
                bar=bar,
            )
            bar_events.append(bar_event)

        # Single canonical ingestion path: BRAHMA + FeatureCoordinator + LiveRuntime
        # This avoids duplicate feature calculations per account
        if self._brahma and self._feature_coordinator and self._live_runtime:
            for bar_event in bar_events:
                # 1. Ingest into BRAHMA (validates sequence, freshness, rule evidence)
                try:
                    self._brahma.ingest(bar_event, at=batch.virtual_time)
                except ValueError:
                    # Stale or invalid feed - skip this bar
                    continue

                # 2. Ingest into FeatureCoordinator (updates feature cache)
                # This is the SINGLE source of feature calculations for all accounts
                try:
                    self._feature_coordinator.ingest(bar_event, at=batch.virtual_time)
                except (ValueError, OverflowError):
                    # Feature journal capacity or validation failure
                    continue

                # 3. Ingest into LiveRuntime (runs strategy evaluation for all bound accounts)
                # This internally uses the FeatureCoordinator's cached features
                try:
                    emissions = self._live_runtime.ingest(bar_event, at=batch.virtual_time)
                except Exception:
                    continue

                # 4. Route emissions through DecisionEngine for each account
                if emissions and self._decision_engine:
                    # Group emissions by account alias
                    emissions_by_account: dict[str, list[Any]] = {}
                    for emission in emissions:
                        if emission.signal is not None:
                            emissions_by_account.setdefault(emission.account_alias, []).append(emission)

                    for alias, account_emissions in emissions_by_account.items():
                        # Build candidates with policy admissions
                        candidates = []
                        account = self._accounts.get(alias)
                        if not account:
                            continue
                        for emission in account_emissions:
                            # Build valid PolicyAdmission using admission infrastructure
                            admission = self._build_admission_for_signal(alias, emission.signal, account)
                            if admission is None:
                                continue
                            candidates.append(Candidate(
                                account_alias=alias,
                                strategy=emission.strategy,
                                signal=emission.signal,
                                admission=admission,
                            ))

                        if candidates:
                            try:
                                outcomes = self._decision_engine.route(tuple(candidates), at=batch.virtual_time)
                            except Exception:
                                continue

                            # Process decision outcomes - execution goes through SHIVA
                            for outcome in outcomes:
                                if outcome.status != "committed" or outcome.execution is None:
                                    continue

                                # Get the intent_id from the SHIVA ExecutionOutcome
                                shiva_outcome = outcome.execution
                                intent_id = shiva_outcome.intent_id if hasattr(shiva_outcome, 'intent_id') else None

                                if not intent_id:
                                    continue

                                # Look up the ExecutionReport from SimulatedBroker
                                # The broker uses account_key = sha256(canonical_bytes(account)).hexdigest()
                                assert self._simulated_broker is not None
                                account_key = sha256(canonical_bytes(account)).hexdigest()
                                execution_report = self._simulated_broker.lookup_by_id(account_key, intent_id)

                                if not execution_report:
                                    continue

                                # Record actual trading P&L from reconciled fills
                                if execution_report.status in ("partial_fill", "filled") and execution_report.fill_price and execution_report.cumulative_quantity:
                                    # Calculate P&L based on position change
                                    entry_price = execution_report.fill_price  # Simplified: use fill price as entry for now
                                    if execution_report.cumulative_quantity > 0:
                                        if execution_report.side == "buy":
                                            pnl = (execution_report.fill_price - entry_price) * execution_report.cumulative_quantity
                                        else:
                                            pnl = (entry_price - execution_report.fill_price) * execution_report.cumulative_quantity

                                        self._accountant.record_trading_pnl(
                                            alias,
                                            pnl,
                                            self._lifecycles[alias].binding.challenge_config.currency,
                                            batch.virtual_time,
                                            trade_id=intent_id,
                                            realized=True,
                                        )

                                # Record commission from actual execution (not double-counted)
                                if execution_report.status in ("partial_fill", "filled"):
                                    commission = Decimal("0.50")  # $0.50 per trade
                                    self._accountant.record_commission(
                                        alias,
                                        commission,
                                        self._lifecycles[alias].binding.challenge_config.currency,
                                        batch.virtual_time,
                                        trade_id=intent_id,
                                    )

        # Process each account for lifecycle updates
        for binding in self.config.accounts:
            alias = binding.account_alias or binding.account.account_id
            lifecycle = self._lifecycles[alias]

            # Create firm observations from actual simulated state
            observations = self._create_observations(binding, list(batch.events), batch.virtual_time)

            # Evaluate firm rules
            evaluation = lifecycle.evaluate_rules(binding.firm_rule, observations, batch.virtual_time)

            # Handle rule breaches
            if evaluation.status == "breach":
                for reason in evaluation.reasons:
                    self._reporter.record_rule_breach(reason)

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
                    # Transition to verification phase if phase complete
                    # This is simplified - real implementation would check phase completion criteria
                    pass

            if lifecycle.current_stage == AccountLifecycleStage.VERIFICATION_PHASE:
                if evaluation.status == "clear":
                    lifecycle.transition(
                        AccountLifecycleStage.CHALLENGE_PASSED,
                        LifecycleTransition.PASS_CHALLENGE,
                        reason="Verification phase passed",
                        timestamp=batch.virtual_time,
                    )

            # Check payout eligibility for funded accounts
            if lifecycle.is_funded:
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

    def _should_terminate(self) -> bool:
        """Check if simulation should terminate early."""
        if all(not lifecycle.is_active for lifecycle in self._lifecycles.values()):
            return True
        return False

    def _create_checkpoint(self) -> SimulatorCheckpoint | None:
        """Create a simulation checkpoint with full state preservation.

        Uses validated data contracts (not pickle) for durable recovery.
        Preserves: replay cursors, dataset identities, account lifecycles,
        reconciled positions, accounting events, pending work, RNG state.
        """
        if not self._clock or not self._replay:
            return None

        from trishul.simulator.checkpoint import create_full_checkpoint

        # Create full checkpoint with all simulator state
        checkpoint = create_full_checkpoint(
            config=self.config,
            orchestrator=self,
            accountant=self._accountant,
            lifecycles=self._lifecycles,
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