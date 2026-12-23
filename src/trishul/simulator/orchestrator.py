"""Replay adapter for the provisioned A24 synthetic offline pipeline."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from typing import Any, Literal

from research_factory import Bar
from shared_features import FeatureSpec
from trishul.a24.brahma import BarEvent, Brahma
from trishul.a24.lifecycle import Receipt, history
from trishul.a24.protective_exit import Exit, protective_receipt, trigger_kind
from trishul.a24.runtime import Emission
from trishul.contracts.execution import OrderIntent
from trishul.contracts.guardian import (
    GuardianControl,
    GuardianObservation,
    GuardianProtection,
    GuardianResolution,
)
from trishul.contracts.policy_integration import Checkpoint, ExposureMember, PolicyAdmission
from trishul.contracts.rule_evidence import record_digest
from trishul.contracts.strategy_protection import StrategyProtection
from trishul.contracts.types import Contract, Digest, Identifier, verified_contract
from trishul.data_factory.calendar import Session, closed_bars
from trishul.data_factory.ticks import Tick
from trishul.offline.runtime import OfflineRuntime
from trishul.risk_authority.eligibility import allocation_intent_id
from trishul.risk_authority.guardian_adapter import FakeProtectiveAdapter, FixtureTarget
from trishul.risk_authority.ledger import _account_key
from trishul.shiva.protected_fixture import position_id
from trishul.simulator.accounting import PayoutAccountant
from trishul.simulator.authority import ReplayAuthority, ReplayAuthoritySettings, require_commit
from trishul.simulator.checkpoint import CheckpointManager, sqlite_digest
from trishul.simulator.clock import VirtualClock, VirtualClockConfig
from trishul.simulator.contracts import (
    AccountLifecycleStage,
    CashFlowEvent,
    CashFlowType,
    ChallengeType,
    ExecutionScenarioType,
    SimulatorCheckpoint,
    SimulatorConfig,
    SimulatorReport,
    checkpoint_digest,
    config_digest,
)
from trishul.simulator.experimental_settlement import (
    FixtureSettlement,
    FixtureSettlementRuntime,
    enable_disposable_fixture,
    settle,
)
from trishul.simulator.lifecycle import AccountLifecycle, LifecycleTransition
from trishul.simulator.multi_account import (
    MultiAccountScenario,
    create_simulator_config_from_scenario,
)
from trishul.simulator.replay import create_replay_controller_from_config
from trishul.simulator.reporting import EquityCurvePoint, SimulationReporter


@dataclass(frozen=True, slots=True)
class SimulationResult:
    config: SimulatorConfig
    report: SimulatorReport
    checkpoints: list[SimulatorCheckpoint]
    duration_seconds: float
    success: bool
    error: str | None = None


@dataclass(frozen=True, slots=True)
class OpenPosition:
    intent: OrderIntent
    protection: StrategyProtection
    entry: Decimal
    quantity: Decimal

    def price(self, tick: Tick) -> Decimal:
        return tick.bid if self.intent.side == "buy" else tick.ask


class BarState(Contract):
    sequence: int
    pending: tuple[Tick, ...]


class ReplayState(Contract):
    authority_digest: str
    lifecycles: dict[str, dict[str, Any]]
    accounting: tuple[CashFlowEvent, ...]
    bars: dict[str, BarState]
    exposure_sequences: dict[str, int]
    guardian_observations: dict[str, GuardianObservation | None]
    equity_curve: tuple[EquityCurvePoint, ...]
    equity_digest: Digest | None = None
    max_equity_drawdown: Decimal = Decimal(0)
    peak_equity: dict[str, Decimal]
    drawdown: dict[str, Decimal]
    trading_days: dict[str, dict[date, Decimal]]
    checkpoint_count: int
    rule_breaches: dict[str, int]
    experimental_exit_slippage: Decimal | None = None
    experimental_trade_slippage: dict[str, Decimal] | None = None


class BarStream:
    """Adapt archived quotes to the frozen completed-bar aggregator."""

    def __init__(self) -> None:
        self.sequence = 0
        self.pending: list[Tick] = []

    def push(self, tick: Tick) -> Bar | None:
        bar = None
        when = tick.event_at.replace(second=0, microsecond=0)
        if self.pending:
            start = self.pending[0].event_at.replace(second=0, microsecond=0)
            if tick.event_at < self.pending[-1].event_at:
                raise ValueError("out-of-order source quote for M1 aggregation")
            if when != start:
                (completed,) = closed_bars(
                    self.pending,
                    Session(start, start + timedelta(minutes=1)),
                    "M1",
                    "bid",
                    tick.available_at,
                )
                bar = Bar(
                    event_at=completed.end,
                    available_at=tick.available_at,
                    timeframe="M1",
                    open=completed.open,
                    high=completed.high,
                    low=completed.low,
                    close=completed.close,
                    volume=Decimal(completed.tick_count),
                    volume_kind="tick",
                )
                self.pending.clear()
                self.sequence += 1
        if len(self.pending) >= 4096:
            raise ValueError("M1 quote buffer capacity exceeded")
        self.pending.append(tick)
        return bar

    def state(self) -> BarState:
        return BarState(schema_version=1, sequence=self.sequence, pending=tuple(self.pending))


class SimulatorOrchestrator:
    """Drive the reviewed offline A24 fixture with ordered historical quotes."""

    def __init__(
        self,
        config: SimulatorConfig,
        *,
        experimental_settlement: bool = False,
        experimental_exit_slippage: Decimal = Decimal(0),
    ) -> None:
        self.config = config
        if (
            not experimental_exit_slippage.is_finite()
            or experimental_exit_slippage < 0
            or (experimental_exit_slippage != 0 and not experimental_settlement)
        ):
            raise ValueError("invalid experimental exit slippage")
        self._experimental_settlement = experimental_settlement
        self._experimental_exit_slippage = experimental_exit_slippage
        self._config_digest = config_digest(config)
        self._reporter = SimulationReporter(config.simulator_id, self._config_digest)
        self._clock = VirtualClock(
            VirtualClockConfig(
                datetime.combine(config.start_date, time.min, UTC),
                datetime.combine(config.end_date, time.max, UTC),
                float(config.virtual_time_acceleration),
            )
        )
        self._replay = create_replay_controller_from_config(config, self._clock)
        self._accountant = PayoutAccountant(config.accounts[0].challenge_config.currency)
        self._lifecycles = {
            item.account_alias or item.account.account_id: AccountLifecycle(
                item, accountant=self._accountant
            )
            for item in config.accounts
        }
        self._brahma = Brahma()
        self._bars: dict[str, BarStream] = {}
        self._authorities: dict[str, ReplayAuthority] = {}
        self._positions: dict[str, OpenPosition] = {}
        self._drawdown: dict[str, Decimal] = {}
        self._trading_days: dict[str, dict[date, Decimal]] = {
            alias: {} for alias in self._lifecycles
        }
        self._checkpoints: list[SimulatorCheckpoint] = []
        self._event_count = 0
        self._trade_slippage: dict[str, Decimal] = {}
        self._recovered_trade_ids: set[str] = set()

    def _store_digests(self) -> tuple[str, str, str]:
        root = self.config.output_root
        return (
            sqlite_digest(root / "risk.sqlite"),
            sqlite_digest(root / "registry.sqlite"),
            sqlite_digest(root / "features.sqlite"),
        )

    def _open(self, checkpoint: SimulatorCheckpoint | None) -> None:
        config = self.config
        if config.authority_settings is None:
            raise ValueError("provisioned offline authority settings required")
        if (
            config.timeframes != ("M1",)
            or config.execution_scenario
            not in {
                ExecutionScenarioType.NOMINAL,
                ExecutionScenarioType.PARTIAL_FILLS,
                ExecutionScenarioType.LOST_ACKNOWLEDGEMENT,
            }
            or config.enabled_faults
        ):
            raise ValueError("unsupported protected replay timeframe or scenario")
        if (
            config.execution_scenario == ExecutionScenarioType.LOST_ACKNOWLEDGEMENT
            and len(config.accounts) != 1
        ):
            raise ValueError("lost acknowledgement replay currently requires one account")
        settings = ReplayAuthoritySettings.model_validate_json(
            config.authority_settings.read_bytes()
        )
        self._authority_digest = settings.checkpoint_digest()
        self._authority_settings = settings
        runtime = settings.runtime
        accounts = {alias: life.binding.account for alias, life in self._lifecycles.items()}
        if (
            runtime.accounts != accounts
            or set(settings.evidence) != set(accounts)
            or len(runtime.bindings) != len(accounts)
            or {item.alias for item in runtime.bindings} != set(accounts)
            or len({life.binding.challenge_config.currency for life in self._lifecycles.values()})
            != 1
        ):
            raise ValueError(
                "one approved binding per offline account and one reporting currency required"
            )
        self._bars = {item.instrument: BarStream() for item in runtime.bindings}
        self._instruments = {item.alias: item.instrument for item in runtime.bindings}
        if checkpoint is None and (config.output_root / "features.sqlite").exists():
            raise ValueError("existing replay journal requires its matching checkpoint")
        strategies = []
        subscriptions: dict[tuple[str, str, FeatureSpec], None] = {}
        for item in runtime.bindings:
            life = self._lifecycles[item.alias]
            evidence = settings.evidence[item.alias]
            if (
                item.timeframe != "M1"
                or item.instrument not in config.instruments
                or evidence.admission.request.sizing.instrument.instrument_id != item.instrument
                or evidence.enrollment.legacy_binding != life.binding.to_firm_binding()
                or evidence.enrollment.legacy_rule != life.binding.firm_rule
            ):
                raise ValueError(
                    "approved strategy, account, instrument or costs do not match replay"
                )
            strategy, spec = item.build()
            strategies.append((strategy, item.alias))
            subscriptions[(item.instrument, item.timeframe, spec)] = None
            self._brahma.remember_rule(item.alias, life.binding.firm_rule)
        self._runtime = OfflineRuntime(
            config.output_root,
            runtime.trust,
            self._clock,
            accounts,
            tuple(strategies),
            tuple(subscriptions),
            runtime.reviewers,
            lose_ack=config.execution_scenario == ExecutionScenarioType.LOST_ACKNOWLEDGEMENT,
        )
        if self._experimental_settlement:
            if len(accounts) != 1:
                raise ValueError("experimental settlement requires one isolated account")
            require_commit(
                enable_disposable_fixture(self._runtime.ledger, confirmation="disposable_fixture")
            )
        if checkpoint is None and history(self._runtime.ledger, accounts):
            raise ValueError("existing execution evidence requires its matching checkpoint")
        saved = (
            ReplayState.model_validate_json(checkpoint.simulator_state)
            if (checkpoint is not None and checkpoint.simulator_state is not None)
            else None
        )
        for alias in accounts:
            authority = ReplayAuthority(self._runtime.ledger, settings, alias)
            self._authorities[alias] = authority
            opening = self._runtime.ledger.checkpoint(authority.source.enrollment.scope)
            if (
                opening is None
                or opening.opening_balance
                != self._lifecycles[alias].binding.challenge_config.account_size
            ):
                raise ValueError("provisioned opening balance does not match configured account")
            if saved is not None:
                authority.exposure_sequence = saved.exposure_sequences[alias]
                authority.guardian_observation = saved.guardian_observations[alias]
        if checkpoint is not None:
            self._restore(checkpoint)
        closed = self._refresh_positions()
        accounting = [
            (event.related_trade_id or "", event.account_alias, event.flow_type, event.amount)
            for event in self._accountant.export_events()
            if event.flow_type in {CashFlowType.TRADING_PNL, CashFlowType.COMMISSION}
        ]
        expected = []
        for key, (exit, pnl) in closed.items():
            expected.append((key, exit.alias, CashFlowType.TRADING_PNL, pnl))
            fee = self._commission(exit.alias, exit.resolution.receipt.reduced_by)
            if fee:
                expected.append((key, exit.alias, CashFlowType.COMMISSION, -fee))
        if sorted(accounting) != sorted(expected):
            raise ValueError("checkpoint accounting does not match reconciled protection")

    def _refresh_positions(self) -> dict[str, tuple[Exit, Decimal]]:
        positions: dict[str, OpenPosition] = {}
        closed: dict[str, tuple[Exit, Decimal]] = {}
        for item in history(self._runtime.ledger, self._runtime.accounts):
            if isinstance(item, Receipt):
                report = item.evidence.report
                alias = item.authorization.alias
                if report.status in {"partial_fill", "filled"}:
                    intent = item.authorization.intent
                    previous = positions.get(alias)
                    if previous is not None and previous.intent != intent:
                        raise ValueError("multiple open fixture positions for an account")
                    if (
                        report.fill_price is None
                        or report.fill_quantity is None
                        or report.cumulative_quantity is None
                    ):
                        raise ValueError("incomplete reconciled fill")
                    prior_quantity = previous.quantity if previous else Decimal(0)
                    if report.cumulative_quantity != prior_quantity + report.fill_quantity:
                        raise ValueError("noncontiguous reconciled fill")
                    if previous is not None and previous.entry != report.fill_price:
                        raise ValueError("mixed-price fills require reviewed cost-basis support")
                    positions[alias] = OpenPosition(
                        intent,
                        item.authorization.protection,
                        report.fill_price,
                        report.cumulative_quantity,
                    )
                elif report.status not in {"accepted", "canceled"}:
                    raise ValueError("unexpected protected execution in replay")
            elif isinstance(item, Exit):
                # The legacy replay exit records a trigger quote, not the actual
                # close price.  Do not silently account an opted-in fixture fill
                # until the fill and liability settlement are integrated.
                with self._runtime.ledger._connect() as db:
                    has_fills = db.execute(
                        "SELECT 1 FROM sqlite_schema WHERE type='table' "
                        "AND name='fixture_guardian_close_fills'"
                    ).fetchone()
                    if (
                        has_fills
                        and db.execute(
                            "SELECT 1 FROM fixture_guardian_close_fills WHERE guardian_intent=?",
                            (item.resolution.intent,),
                        ).fetchone()
                    ):
                        if not getattr(self, "_experimental_settlement", False):
                            raise ValueError("synthetic close fill requires reconciled settlement")
                        settled = db.execute(
                            "SELECT digest,payload FROM fixture_settlement_events WHERE guardian_intent=?",
                            (item.resolution.intent,),
                        ).fetchone()
                        if settled is None:
                            raise ValueError("synthetic settlement is pending")
                        settlement = verified_contract(FixtureSettlement, settled[1], settled[0])
                        if item.remaining != 0 or item.alias not in positions:
                            raise ValueError("unsupported experimental partial exit")
                        position = positions.pop(item.alias)
                        if (
                            item.intent != position.intent
                            or settlement.intent != item.intent.intent_id
                        ):
                            raise ValueError("experimental settlement ownership mismatch")
                        closed[item.intent.intent_id] = (
                            item,
                            settlement.realized_pnl + settlement.commission,
                        )
                        continue
                if item.remaining != 0 or item.price is None or item.alias not in positions:
                    raise ValueError("unsupported or incomplete fixture reduction")
                position = positions.pop(item.alias)
                if (
                    item.intent != position.intent
                    or item.resolution.receipt.reduced_by != position.quantity
                ):
                    raise ValueError("reconciled protection differs from the witnessed entry")
                closed[item.intent.intent_id] = item, self._pnl(item.alias, position, item.price)
        self._positions = positions
        return closed

    def _pnl(self, alias: str, position: OpenPosition, price: Decimal) -> Decimal:
        instrument = self._authorities[alias].source.admission.request.sizing.instrument
        move = price - position.entry if position.intent.side == "buy" else position.entry - price
        tick_size, tick_value = instrument.tick_size, instrument.tick_value
        assert tick_size is not None and tick_value is not None
        return move / tick_size * tick_value * position.quantity

    def _commission(self, alias: str, quantity: Decimal) -> Decimal:
        sizing = self._authorities[alias].source.admission.request.sizing
        return sizing.fixed_fee + sizing.round_trip_fee_per_lot * quantity

    def _balance(self, alias: str) -> Decimal:
        flow = self._accountant.get_account_flow(alias)
        initial = self._lifecycles[alias].binding.challenge_config.account_size
        return initial + flow.trading_pnl_realized - flow.total_commissions - flow.total_swaps

    def _mark(
        self, alias: str, at: datetime, tick: Tick
    ) -> tuple[Checkpoint, Decimal, Decimal, Decimal]:
        authority = self._authorities[alias]
        position = self._positions.get(alias)
        balance = self._balance(alias)
        floating = self._pnl(alias, position, position.price(tick)) if position else Decimal(0)
        equity = balance + floating
        used = position.quantity * authority.source.margin_per_lot if position else Decimal(0)
        margin = max(Decimal(0), equity - used)
        prior = self._runtime.ledger.checkpoint(authority.source.enrollment.scope)
        boundary = at if prior is not None and prior.next_boundary_before == at else None
        flow = self._accountant.get_account_flow(alias)
        checkpoint = authority.mark(
            at, balance, floating, flow.total_commissions + flow.total_swaps, boundary=boundary
        )
        self._reporter.record_equity_point(at, equity, balance, account_alias=alias)
        return checkpoint, balance, equity, margin

    def _lifecycle(self, alias: str, checkpoint: Checkpoint, at: datetime) -> None:
        life = self._lifecycles[alias]
        stage = life.current_stage
        breached = []
        for kind, state in (
            ("daily_breach", checkpoint.legacy_daily),
            ("overall_breach", checkpoint.legacy_overall),
        ):
            if state is not None:
                self._drawdown[alias] = max(self._drawdown.get(alias, Decimal(0)), state.loss)
                if state.breached_at is not None:
                    breached.append(kind)
        if breached and life.is_active:
            if life.is_in_challenge:
                life.transition(
                    AccountLifecycleStage.CHALLENGE_FAILED,
                    LifecycleTransition.FAIL_CHALLENGE,
                    reason=breached[0],
                    timestamp=at,
                )
                self._reporter.record_challenge_failure(breached[0])
            elif life.can_transition(AccountLifecycleStage.ACCOUNT_TERMINATED):
                life.transition(
                    AccountLifecycleStage.ACCOUNT_TERMINATED,
                    LifecycleTransition.TERMINATE_ACCOUNT,
                    reason=breached[0],
                    timestamp=at,
                )
            for kind in breached:
                self._reporter.record_rule_breach(kind)
        elif not breached and not checkpoint.latched:
            config = life.binding.challenge_config
            days = self._trading_days[alias]
            target = config.account_size * config.profit_target_pct / 100
            if (
                stage
                in {
                    AccountLifecycleStage.EVALUATION_ACTIVE,
                    AccountLifecycleStage.VERIFICATION_PHASE,
                }
                and alias not in self._positions
                and days
                and self._balance(alias) - config.account_size >= target
                and len(days) >= config.min_trading_days
                and sum(pnl > 0 for pnl in days.values()) >= config.min_profitable_days
                and life.binding.current_phase == len(config.phases) - 1
            ):
                if (
                    stage == AccountLifecycleStage.EVALUATION_ACTIVE
                    and config.challenge_type == ChallengeType.ONE_STEP
                ):
                    life.transition(
                        AccountLifecycleStage.VERIFICATION_PHASE,
                        LifecycleTransition.START_VERIFICATION,
                        reason="one-step evaluation target and trading days met",
                        timestamp=at,
                    )
                if life.current_stage == AccountLifecycleStage.VERIFICATION_PHASE:
                    life.transition(
                        AccountLifecycleStage.CHALLENGE_PASSED,
                        LifecycleTransition.PASS_CHALLENGE,
                        reason="configured profit target and trading days met",
                        timestamp=at,
                    )
                    self._reporter.record_challenge_pass()

    def _reduction(
        self,
        alias: str,
        position: OpenPosition,
        tick: Tick,
        at: datetime,
        checkpoint: Checkpoint,
        margin: Decimal,
    ) -> None:
        price = position.price(tick)
        trigger = trigger_kind(position.protection, price)
        authority = self._authorities[alias]
        ledger = self._runtime.ledger
        order = position.intent
        target = position_id(order.intent_id)
        side: Literal["long", "short"] = "long" if order.side == "buy" else "short"
        balances = ledger.balances(order.session.account)
        if balances is None:
            raise ValueError("missing reserved risk for a protected position")
        risk = balances[0].total
        liability = ExposureMember(
            schema_version=1,
            obligation=order.intent_id,
            kind="reservation",
            group=authority.source.admission.group,
            instrument_id=order.instrument_id,
            side=side,
            quantity=order.quantity,
            risk=risk,
        )
        member = ExposureMember(
            schema_version=1,
            obligation=target,
            kind="position",
            group=liability.group,
            instrument_id=order.instrument_id,
            side=side,
            quantity=position.quantity,
            risk=risk,
        )
        if trigger is None:
            authority.publish(tick, at, checkpoint, margin, (member, liability))
            return
        refs = authority.publish(tick, at, checkpoint, margin, (member, liability))
        request = GuardianProtection(
            schema_version=1,
            session=order.session,
            policy=record_digest(authority.source.policy),
            registry=refs[0],
            reconciliation=refs[1],
            request_id=f"exit-{target}",
            obligation=target,
            target_id=target,
            side=side,
            action="reduce",
            reduce_by=position.quantity,
            expires_at=at + timedelta(seconds=30),
        )
        engine = self._runtime.engine
        proposer = authority.settings.proposer
        require_commit(
            engine.queue_exit(
                order.intent_id,
                request,
                authority.review(request, "protect", at),
                proposer,
                price=price,
            )
        )
        intent = ledger.protective_intent(order.session, request.request_id)
        if intent is None:
            raise ValueError("reviewed reduction intent missing")
        execution_price = price
        if self._experimental_settlement:
            execution_price = (
                price - self._experimental_exit_slippage
                if side == "long"
                else price + self._experimental_exit_slippage
            )
        adapter = FakeProtectiveAdapter(
            (FixtureTarget(order.session, target, "reduce", side, position.quantity),),
            execution_price=execution_price if self._experimental_settlement else None,
            commission=self._commission(alias, position.quantity)
            if self._experimental_settlement
            else Decimal(0),
            currency=self._lifecycles[alias].binding.challenge_config.currency,
        )
        require_commit(ledger.step_protection(order.session, request.request_id, adapter))
        receipt = protective_receipt(ledger, request)
        if receipt is None:
            raise ValueError("durable protective execution receipt missing")
        # The synthetic settlement observation follows the committed effect.
        at = receipt.at + timedelta(microseconds=1)
        if at > self._clock.end_time:
            raise ValueError("protective settlement falls outside replay window")
        self._clock.advance_to(at)
        refs = authority.publish(tick, at, checkpoint, margin, (liability,), observe=False)
        resolution = GuardianResolution(
            schema_version=1,
            intent=record_digest(intent),
            receipt=receipt,
            registry=refs[0],
            reconciliation=refs[1],
        )
        require_commit(
            engine.reconcile_exit(
                resolution,
                authority.review(resolution, "resolve", at),
                proposer,
            )
        )
        if self._experimental_settlement:
            with ledger._connect() as connection:
                account_row = connection.execute(
                    "SELECT portfolio_id FROM accounts WHERE id=?",
                    (record_digest(order.session.account),),
                ).fetchone()
            if account_row is None:
                raise ValueError("experimental account missing")
            result = settle(
                ledger,
                order.session.account,
                account_row[0],
                order.intent_id,
                record_digest(intent),
            )
            require_commit(result)
            with ledger._connect() as connection:
                settlement_row = connection.execute(
                    "SELECT digest FROM fixture_settlement_events WHERE guardian_intent=?",
                    (record_digest(intent),),
                ).fetchone()
            if settlement_row is None:
                raise ValueError("experimental settlement evidence missing")

            def refresh() -> None:
                current = ledger.checkpoint(authority.source.enrollment.scope)
                if current is None:
                    raise ValueError("experimental checkpoint missing")
                mark = current.latest.observation
                if mark.gross_balance is None or mark.fees is None:
                    raise ValueError("experimental balance missing")
                authority.publish(
                    tick,
                    at,
                    current,
                    max(Decimal(0), mark.gross_balance - mark.fees),
                    (),
                    observe=False,
                )

            coordinator = FixtureSettlementRuntime(
                ledger,
                authority.source.enrollment.scope,
                proposer,
                refresh,
                lambda action: authority.review(action, "settlement-reset", at),
            )
            require_commit(coordinator.advance(settlement_row[0]))
            current = ledger.checkpoint(authority.source.enrollment.scope)
            if (
                current is None
                or current.latest.observation.gross_balance is None
                or current.latest.observation.fees is None
            ):
                raise ValueError("experimental checkpoint missing")
            authority.publish(
                tick,
                at,
                current,
                max(
                    Decimal(0),
                    current.latest.observation.gross_balance - current.latest.observation.fees,
                ),
                (),
            )
            state = ledger.guardian_state(order.session)
            if state is None or state.mode != "recovery":
                raise ValueError("experimental guardian recovery unavailable")
            control = GuardianControl(
                schema_version=1,
                session=order.session,
                expected_state=record_digest(state),
                action="reset",
                reason="fixture-settlement-reconciled",
            )
            require_commit(
                ledger.control_guardian(
                    control, authority.review(control, "guardian-reset", at), proposer
                )
            )
        closed = self._refresh_positions()
        reconciled = closed.get(order.intent_id)
        if alias in self._positions or reconciled is None or reconciled[0].resolution != resolution:
            raise ValueError("protected reduction did not close original position")
        _, pnl = reconciled
        self._accountant.record_trading_pnl(
            alias,
            pnl,
            self._lifecycles[alias].binding.challenge_config.currency,
            at,
            trade_id=order.intent_id,
            realized=True,
        )
        commission = self._commission(alias, receipt.reduced_by)
        if commission:
            self._accountant.record_commission(
                alias,
                commission,
                self._lifecycles[alias].binding.challenge_config.currency,
                at,
                trade_id=order.intent_id,
            )
        day = at.date()
        net = pnl - commission
        self._trading_days[alias][day] = self._trading_days[alias].get(day, Decimal(0)) + net
        slippage = Decimal(0)
        if self._experimental_settlement:
            slippage = abs(
                self._pnl(alias, position, price) - self._pnl(alias, position, execution_price)
            )
        if self._experimental_settlement:
            self._trade_slippage[order.intent_id] = slippage
        self._reporter.record_trade(
            alias, net, commission, Decimal(0), at, net > 0, slippage=slippage
        )

    def _tick(self, tick: Tick) -> None:
        at = max(tick.available_at, self._clock.current_time)
        if at > self._clock.end_time:
            raise ValueError("noncausal or out-of-window quote receipt")
        self._clock.advance_to(at)
        closing = set(self._positions)
        for alias, position in tuple(self._positions.items()):
            if position.intent.instrument_id != tick.instrument:
                continue
            checkpoint, _, _, margin = self._mark(alias, at, tick)
            self._reduction(alias, position, tick, at, checkpoint, margin)
            at = self._clock.current_time
            if alias not in self._positions:
                checkpoint, _, _, _ = self._mark(alias, at, tick)
            self._lifecycle(alias, checkpoint, at)
        stream = self._bars.get(tick.instrument)
        if stream is None:
            return
        for alias, life in self._lifecycles.items():
            if (
                self._instruments[alias] == tick.instrument
                and at >= life.binding.opened_at
                and life.current_stage == AccountLifecycleStage.CHALLENGE_PURCHASED
            ):
                life.transition(
                    AccountLifecycleStage.EVALUATION_ACTIVE,
                    LifecycleTransition.START_EVALUATION,
                    reason="first eligible replay quote",
                    timestamp=at,
                )
        bar = stream.push(tick)
        if bar is None:
            return
        event = BarEvent(tick.instrument, "M1", stream.sequence, bar)

        accepted_ids: dict[str, str] = {}

        def admission(emission: Emission) -> PolicyAdmission | None:
            alias, signal = emission.account_alias, emission.signal
            life = self._lifecycles[alias]
            if (
                signal is None
                or alias in closing
                or at < life.binding.opened_at
                or life.current_stage
                not in {
                    AccountLifecycleStage.EVALUATION_ACTIVE,
                    AccountLifecycleStage.VERIFICATION_PHASE,
                    AccountLifecycleStage.FUNDED_ACTIVATED,
                    AccountLifecycleStage.PAYOUT_ELIGIBLE,
                }
                or self._brahma.rule(alias, at=at) is None
            ):
                return None
            authority = self._authorities[alias]
            checkpoint, balance, equity, margin = self._mark(alias, at, tick)
            refs = authority.publish(tick, at, checkpoint, margin, ())
            self._lifecycle(alias, checkpoint, at)
            if checkpoint.latched or not life.is_active:
                return None
            protection = self._runtime.engine.runtime.protection_evidence(
                alias, life.binding.account, signal
            )
            template = authority.select_admission(
                tick, at, protection.reference_price, protection.stop, signal.side
            )
            if template is None:
                self._reporter.add_warning(
                    "entry denied: reviewed sizing does not match replay quote"
                )
                return None
            intent_id = allocation_intent_id(signal, life.binding.account)
            if intent_id in self._recovered_trade_ids:
                self._reporter.add_warning(f"entry denied: already recovered intent {intent_id}")
                return None
            accepted_ids[alias] = intent_id
            return authority.admission(
                template, signal, checkpoint, refs, balance, equity, margin, at
            )

        _, outcomes = self._runtime.ingest(event, at=at, admission=admission)
        for outcome in outcomes:
            alias = outcome.account_alias
            if outcome.status == "unknown":
                if (
                    outcome.reason != "reconcile_original_claim"
                    or self.config.execution_scenario != ExecutionScenarioType.LOST_ACKNOWLEDGEMENT
                ):
                    raise ValueError(f"entry requires reconciliation: {outcome.reason}")
                recovered = self._runtime.engine.reconcile(alias, accepted_ids[alias])
                if recovered.status != "committed":
                    raise ValueError(f"entry lookup refused: {recovered.reason}")
            elif outcome.status != "committed" or outcome.execution is None:
                self._reporter.add_warning(f"entry {outcome.status}: {outcome.reason}")
                continue
            orders = [
                item
                for item in history(self._runtime.ledger, {alias: self._runtime.accounts[alias]})
                if isinstance(item, Receipt)
                and item.evidence.report.status == "accepted"
                and item.authorization.intent.intent_id == accepted_ids[alias]
            ]
            accepted = orders[-1]
            order = accepted.authorization.intent
            engine = self._runtime.engine
            price = accepted.authorization.protection.reference_price
            if self.config.execution_scenario == ExecutionScenarioType.PARTIAL_FILLS:
                spec = self._authorities[alias].source.admission.request.sizing.instrument
                step, minimum = spec.quantity_step, spec.minimum_quantity
                if step is None or minimum is None:
                    raise ValueError("partial fill quantity precision is unavailable")
                first = (order.quantity // (2 * step)) * step
                if not minimum <= first < order.quantity:
                    raise ValueError("approved quantity cannot be split at the fixture step")
                partial = engine.advance(
                    alias, order.intent_id, "partial_fill", cumulative=first, fill_price=price
                )
                if partial.status != "committed":
                    raise ValueError(f"partial fill requires reconciliation: {partial.reason}")
            fill = engine.advance(
                alias, order.intent_id, "filled", cumulative=order.quantity, fill_price=price
            )
            if fill.status != "committed":
                raise ValueError(f"entry fill requires reconciliation: {fill.reason}")
            self._refresh_positions()
            if alias not in self._positions:
                raise ValueError("reconciled fill did not open a position")

    def _checkpoint(self) -> SimulatorCheckpoint:
        risk, registry, features = self._store_digests()
        self._reporter.record_checkpoint()
        state = ReplayState(
            schema_version=1,
            authority_digest=self._authority_digest,
            lifecycles={alias: life.get_state_dict() for alias, life in self._lifecycles.items()},
            accounting=tuple(self._accountant.export_events()),
            bars={instrument: stream.state() for instrument, stream in self._bars.items()},
            exposure_sequences={
                alias: item.exposure_sequence for alias, item in self._authorities.items()
            },
            guardian_observations={
                alias: item.guardian_observation for alias, item in self._authorities.items()
            },
            equity_curve=tuple(self._reporter.metrics.equity_curve),
            equity_digest=self._reporter.metrics.equity_digest,
            max_equity_drawdown=self._reporter.metrics.max_equity_drawdown,
            peak_equity=self._reporter.metrics.account_peaks,
            drawdown=self._drawdown,
            trading_days=self._trading_days,
            checkpoint_count=self._reporter.metrics.checkpoint_count,
            rule_breaches=dict(self._reporter.metrics.rule_breaches),
            experimental_exit_slippage=(
                self._experimental_exit_slippage if self._experimental_settlement else None
            ),
            experimental_trade_slippage=(
                dict(self._trade_slippage) if self._experimental_settlement else None
            ),
        )
        replay = self._replay.get_checkpoint()
        checkpoint = replay.model_copy(
            update={
                "accounts": tuple(life.binding for life in self._lifecycles.values()),
                "simulator_state": state.model_dump_json(),
                "risk_ledger_digest": risk,
                "guardian_ledger_digest": risk,
                "shiva_broker_state": risk,
                "registry_digest": registry,
                "feature_cache_state": features,
            }
        )
        checkpoint = checkpoint.model_copy(update={"checkpoint_id": checkpoint_digest(checkpoint)})
        CheckpointManager(self.config.output_root / "checkpoints").save_checkpoint(checkpoint)
        self._checkpoints.append(checkpoint)
        self._checkpoints = self._checkpoints[-1:]
        return checkpoint

    def _restore(self, checkpoint: SimulatorCheckpoint) -> None:
        if (
            checkpoint.checkpoint_id != checkpoint_digest(checkpoint)
            or checkpoint.simulator_state is None
        ):
            raise ValueError("restart requires a complete verified simulator checkpoint")
        state = ReplayState.model_validate_json(checkpoint.simulator_state)
        if self._experimental_settlement:
            if (
                state.experimental_exit_slippage != self._experimental_exit_slippage
                or state.experimental_trade_slippage is None
                or any(value < 0 for value in state.experimental_trade_slippage.values())
            ):
                raise ValueError("experimental checkpoint slippage evidence does not match")
            trade_ids = {
                event.related_trade_id
                for event in state.accounting
                if event.flow_type == CashFlowType.TRADING_PNL
            }
            if None in trade_ids or trade_ids != set(state.experimental_trade_slippage):
                raise ValueError("experimental checkpoint trade evidence is incomplete")
            self._trade_slippage = dict(state.experimental_trade_slippage)
        elif state.experimental_trade_slippage is not None:
            raise ValueError("experimental checkpoint requires disposable fixture opt-in")
        risk, registry, features = self._store_digests()
        if (
            (
                checkpoint.risk_ledger_digest,
                checkpoint.guardian_ledger_digest,
                checkpoint.shiva_broker_state,
            )
            != (risk, risk, risk)
            or (checkpoint.registry_digest, checkpoint.feature_cache_state) != (registry, features)
            or state.authority_digest != self._authority_digest
        ):
            self._recover_advanced_stores(checkpoint, state)
        self._replay.restore_checkpoint(checkpoint)
        self._lifecycles = {
            alias: AccountLifecycle.from_state_dict(value, self._accountant)
            for alias, value in state.lifecycles.items()
        }
        self._drawdown = state.drawdown
        self._trading_days = state.trading_days
        self._event_count = checkpoint.event_sequence
        metrics = self._reporter.metrics
        metrics.event_count = self._event_count
        metrics.checkpoint_count = state.checkpoint_count
        metrics.rule_breaches.update(state.rule_breaches)
        self._reporter.restore_equity(
            state.equity_curve, state.equity_digest, state.max_equity_drawdown
        )
        metrics.account_peaks.update(state.peak_equity)
        commissions = {
            event.related_trade_id: -event.amount
            for event in state.accounting
            if event.flow_type == CashFlowType.COMMISSION
        }
        for event in state.accounting:
            self._accountant.record_event(event)
            if event.flow_type == CashFlowType.TRADING_PNL:
                fee = commissions.get(event.related_trade_id, Decimal(0))
                net = event.amount - fee
                self._reporter.record_trade(
                    event.account_alias,
                    net,
                    fee,
                    Decimal(0),
                    event.timestamp,
                    net > 0,
                    slippage=self._trade_slippage.get(event.related_trade_id or "", Decimal(0)),
                )
        for life in self._lifecycles.values():
            for transition in life.history:
                if transition.transition == LifecycleTransition.PASS_CHALLENGE:
                    self._reporter.record_challenge_pass()
                elif transition.transition == LifecycleTransition.FAIL_CHALLENGE:
                    self._reporter.record_challenge_failure(transition.reason)
        for instrument, saved in state.bars.items():
            stream = self._bars[instrument]
            for tick in saved.pending:
                if stream.push(tick) is not None:
                    raise ValueError("checkpoint contains multiple unfinished bars")
            stream.sequence = saved.sequence

    def _recovery_tick(self, at: datetime) -> Tick:
        instrument = next(iter(self._instruments.values()))
        authority = next(iter(self._authorities.values()))
        tick_size = authority.source.admission.request.sizing.instrument.tick_size or Decimal(1)
        return Tick(
            "synthetic",
            instrument,
            instrument,
            "recovery",
            self._event_count,
            at,
            at,
            "event_time_proxy",
            tick_size,
            tick_size,
        )

    def _recover_advanced_stores(self, checkpoint: SimulatorCheckpoint, state: ReplayState) -> None:
        from trishul.simulator.contracts import CashFlowType

        ledger = self._runtime.ledger
        accounts = self._runtime.accounts
        if len(accounts) != 1:
            raise ValueError("checkpoint authority evidence does not match durable stores")
        account = list(accounts.values())[0]
        alias = next(iter(self._lifecycles))
        authority = self._authorities[alias]
        scope = authority.source.enrollment.scope
        proposer = self._authority_settings.proposer
        instrument = authority.source.admission.request.sizing.instrument

        checkpoint_trade_ids = {
            event.related_trade_id
            for event in state.accounting
            if event.flow_type == CashFlowType.TRADING_PNL and event.related_trade_id is not None
        }

        key = _account_key(account)
        with ledger._connect() as db:
            rows = db.execute(
                "SELECT digest,payload FROM fixture_settlement_events WHERE account=? ORDER BY rowid",
                (key,),
            ).fetchall()

        if not rows:
            raise ValueError("checkpoint authority evidence does not match durable stores")

        store_events = [
            (row[0], verified_contract(FixtureSettlement, row[1], row[0])) for row in rows
        ]
        store_trade_ids = {event.intent for _, event in store_events}

        missing = checkpoint_trade_ids - store_trade_ids
        if missing:
            raise ValueError("checkpoint authority evidence does not match durable stores")

        at = store_events[-1][1].at
        tick = self._recovery_tick(at)

        def refresh() -> None:
            current = ledger.checkpoint(scope)
            if current is None:
                raise ValueError("experimental checkpoint missing")
            mark = current.latest.observation
            if mark.gross_balance is None or mark.fees is None:
                raise ValueError("experimental balance missing")
            authority.publish(
                tick,
                at,
                current,
                max(Decimal(0), mark.gross_balance - mark.fees),
                (),
                observe=False,
            )

        coordinator = FixtureSettlementRuntime(
            ledger,
            scope,
            proposer,
            refresh,
            lambda action: authority.review(action, "settlement-reset", at),
        )

        recovered: set[str] = set()
        newly_committed = False
        with ledger._connect() as db_conn:
            for digest, event in store_events:
                if event.intent in checkpoint_trade_ids:
                    continue

                intent_row = db_conn.execute(
                    "SELECT 1 FROM intents WHERE account=? AND id=? LIMIT 1",
                    (key, event.intent),
                ).fetchone()
                if intent_row is None:
                    raise ValueError("checkpoint authority evidence does not match durable stores")

                try:
                    result = coordinator.advance(digest)
                except ValueError as exc:
                    raise ValueError(
                        "checkpoint authority evidence does not match durable stores"
                    ) from exc
                if result.status not in {"committed", "replayed"}:
                    raise ValueError(f"recovery failed for trade {event.intent}: {result.reason}")
                if result.status == "committed":
                    newly_committed = True

                gross_pnl = event.realized_pnl + event.commission
                self._accountant.record_event(
                    CashFlowEvent(
                        event_id=event.event_id,
                        account_alias=alias,
                        timestamp=event.at,
                        flow_type=CashFlowType.TRADING_PNL,
                        amount=gross_pnl,
                        currency=event.currency,
                        description="Synthetic net realized settlement (recovered)",
                        related_trade_id=event.intent,
                    )
                )
                if event.commission:
                    self._accountant.record_event(
                        CashFlowEvent(
                            event_id=event.event_id + "-commission",
                            account_alias=alias,
                            timestamp=event.at,
                            flow_type=CashFlowType.COMMISSION,
                            amount=-event.commission,
                            currency=event.currency,
                            description="Synthetic settlement commission (recovered)",
                            related_trade_id=event.intent,
                        )
                    )

                fee = event.commission
                net = event.realized_pnl
                slippage = self._recovery_slippage(event, instrument)
                self._reporter.record_trade(
                    alias,
                    net,
                    fee,
                    Decimal(0),
                    event.at,
                    net > 0,
                    slippage=slippage,
                )
                day = event.at.date()
                self._trading_days[alias][day] = (
                    self._trading_days[alias].get(day, Decimal(0)) + net
                )
                self._trade_slippage[event.intent] = slippage
                recovered.add(event.intent)

        if not newly_committed and store_events:
            raise ValueError("checkpoint authority evidence does not match durable stores")

        self._recovered_trade_ids.update(recovered)

    def _recovery_slippage(self, event: FixtureSettlement, instrument: Any) -> Decimal:
        if not self._experimental_settlement:
            return Decimal(0)
        tick_size = instrument.tick_size
        tick_value = instrument.tick_value
        if tick_size is None or tick_value is None:
            return Decimal(0)
        return self._experimental_exit_slippage / tick_size * tick_value * event.settled_quantity

    def run(
        self, *, checkpoint: SimulatorCheckpoint | None = None, max_events: int | None = None
    ) -> SimulationResult:
        start = perf_counter()
        start_time = datetime.now(UTC)
        error = None
        try:
            if self._replay.is_complete and checkpoint is None:
                raise ValueError("Simulation completed with zero market events processed")
            if max_events is not None and max_events <= 0:
                raise ValueError("event limit must be positive")
            with closing(
                sqlite3.connect(self.config.output_root / ".simulator-owner.sqlite", timeout=0)
            ) as lock:
                lock.execute("BEGIN IMMEDIATE")
                self._open(checkpoint)
                remaining = max_events
                while remaining != 0 and not self._replay.is_complete:
                    count = (
                        min(remaining, self.config.replay_batch_size)
                        if remaining
                        else self.config.replay_batch_size
                    )
                    batch = self._replay.next_batch(count, advance_clock=False)
                    if batch is None:
                        break
                    for event in batch.events:
                        self._tick(event.tick)
                    old_count = self._event_count
                    self._event_count += len(batch.events)
                    self._reporter.record_system_metrics(events_processed=len(batch.events))
                    if remaining is not None:
                        remaining -= len(batch.events)
                    if (
                        self._event_count // self.config.checkpoint_interval
                        > old_count // self.config.checkpoint_interval
                    ):
                        self._checkpoint()
                if (
                    not self._checkpoints
                    or self._checkpoints[-1].event_sequence != self._event_count
                ):
                    self._checkpoint()
        except (ValueError, OSError, RuntimeError, sqlite3.Error) as failure:
            error = str(failure)
        finally:
            self._replay.close()
        metrics = self._reporter.metrics
        metrics.challenge_starts = sum(
            binding.lifecycle_stage
            in (
                AccountLifecycleStage.EVALUATION_ACTIVE,
                AccountLifecycleStage.VERIFICATION_PHASE,
            )
            or any(
                event.transition == LifecycleTransition.START_EVALUATION
                for event in self._lifecycles[
                    binding.account_alias or binding.account.account_id
                ].history
            )
            for binding in self.config.accounts
        )
        for cash_flow in self._accountant.export_events():
            self._reporter.record_cash_flow(
                {"flow_type": cash_flow.flow_type, "amount": cash_flow.amount}
            )
        self._reporter.set_timing(start_time, datetime.now(UTC))
        self._reporter.account_drawdown = dict(self._drawdown)
        self._reporter.account_stages = {
            alias: life.current_stage for alias, life in self._lifecycles.items()
        }
        self._reporter.open_positions = {
            alias: item.quantity for alias, item in self._positions.items()
        }
        self._reporter.balances = {alias: self._balance(alias) for alias in self._lifecycles}
        return SimulationResult(
            self.config,
            self._reporter.generate_report(),
            self._checkpoints,
            perf_counter() - start,
            error is None,
            error,
        )


def run_simulation_from_config(config: SimulatorConfig) -> SimulationResult:
    return SimulatorOrchestrator(config).run()


def run_simulation_from_scenario(
    scenario: MultiAccountScenario,
    simulator_id: str,
    data_root: Path,
    output_root: Path,
    seed: int = 0,
) -> SimulationResult:
    config = create_simulator_config_from_scenario(
        scenario, Identifier(simulator_id), data_root, output_root, seed
    )
    return run_simulation_from_config(config)
