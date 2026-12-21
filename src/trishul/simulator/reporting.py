"""Simulation Reporting for Dashboard Integration.

Generates structured, machine-readable results suitable for future Dashboard integration.
Includes trading performance, prop firm performance, business performance, and system metrics.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Any

from trishul.dashboard.models import (
    DashboardSnapshot,  # Reuse existing Dashboard models
    ExecutionView,
    PerformanceView,
)
from trishul.simulator.contracts import (
    AccountLifecycleStage,
    BusinessPerformance,
    PropFirmPerformance,
    SimulatorConfig,
    SimulatorReport,
    SystemPerformance,
    TradingPerformance,
    report_digest,
)


class ReportSection(StrEnum):
    """Report sections for modular generation."""

    TRADING = "trading"
    PROP_FIRM = "prop_firm"
    BUSINESS = "business"
    SYSTEM = "system"
    SCENARIOS = "scenarios"
    FAULTS = "faults"
    WARNINGS = "warnings"


@dataclass(frozen=True, slots=True)
class EquityCurvePoint:
    """Single point on equity curve."""

    timestamp: datetime
    equity: Decimal
    balance: Decimal
    drawdown: Decimal
    account_alias: str = ""


@dataclass(slots=True)
class SimulationMetrics:
    """Accumulated metrics during simulation."""

    # Trading metrics
    trades: list[dict[str, Any]] = field(default_factory=list)
    equity_curve: list[EquityCurvePoint] = field(default_factory=list)
    equity_digest: str = "0" * 64
    max_equity_drawdown: Decimal = Decimal(0)
    account_peaks: dict[str, Decimal] = field(default_factory=dict)

    # Prop firm metrics
    challenge_starts: int = 0
    challenge_passes: int = 0
    challenge_failures: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    funded_activations: int = 0
    rule_breaches: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    payouts_requested: int = 0
    payouts_approved: int = 0
    payouts_denied: int = 0
    payouts_received: int = 0
    scaling_events: int = 0

    # Business metrics
    cash_flow_events: list[dict[str, Any]] = field(default_factory=list)

    # System metrics
    event_count: int = 0
    start_time: datetime | None = None
    end_time: datetime | None = None
    cpu_samples: list[float] = field(default_factory=list)
    memory_samples: list[int] = field(default_factory=list)
    latency_samples: list[int] = field(default_factory=list)  # microseconds
    account_skew_samples: list[int] = field(default_factory=list)
    checkpoint_count: int = 0
    fault_count: int = 0
    duplicate_avoided: int = 0


class SimulationReporter:
    """Generates simulation reports from accumulated metrics.

    Produces machine-readable SimulatorReport contracts and optional
    DashboardSnapshot for visualization.
    """

    def __init__(
        self,
        simulator_id: str,
        config_digest: str,
        metrics: SimulationMetrics | None = None,
    ) -> None:
        self._simulator_id = simulator_id
        self._config_digest = config_digest
        self._metrics = metrics or SimulationMetrics()
        self._warnings: list[str] = []
        self.account_drawdown: dict[str, Decimal] = {}
        self.account_stages: dict[str, AccountLifecycleStage] = {}
        self.open_positions: dict[str, Decimal] = {}
        self.balances: dict[str, Decimal] = {}

    @property
    def metrics(self) -> SimulationMetrics:
        return self._metrics

    def record_trade(
        self,
        account_alias: str,
        pnl: Decimal,
        commission: Decimal,
        swap: Decimal,
        timestamp: datetime,
        is_win: bool,
        *,
        slippage: Decimal = Decimal(0),
    ) -> None:
        """Record a completed trade."""
        self._metrics.trades.append(
            {
                "account": account_alias,
                "pnl": pnl,
                "commission": commission,
                "swap": swap,
                "slippage": slippage,
                "timestamp": timestamp.isoformat(),
                "is_win": is_win,
            }
        )

    def record_equity_point(
        self,
        timestamp: datetime,
        equity: Decimal,
        balance: Decimal,
        *,
        account_alias: str = "",
    ) -> None:
        """Record an equity curve point."""
        peak = max(self._metrics.account_peaks.get(account_alias, equity), equity)
        self._metrics.account_peaks[account_alias] = peak
        drawdown = (peak - equity) / peak if peak > 0 else Decimal(0)

        point = EquityCurvePoint(timestamp, equity, balance, drawdown, account_alias)
        self._accumulate_equity(point)

    def _accumulate_equity(self, point: EquityCurvePoint) -> None:
        metrics = self._metrics
        payload = json.dumps(
            [
                point.account_alias,
                point.timestamp.isoformat(),
                str(point.equity),
                str(point.balance),
                str(point.drawdown),
            ],
            separators=(",", ":"),
        ).encode()
        metrics.equity_digest = hashlib.sha256(
            bytes.fromhex(metrics.equity_digest) + payload
        ).hexdigest()
        metrics.max_equity_drawdown = max(metrics.max_equity_drawdown, point.drawdown)
        if len(metrics.equity_curve) == 64:
            del metrics.equity_curve[0]
        metrics.equity_curve.append(point)

    def restore_equity(
        self, recent: tuple[EquityCurvePoint, ...], digest: str | None, max_drawdown: Decimal
    ) -> None:
        if digest is None:
            for point in recent:
                self._accumulate_equity(point)
            return
        self._metrics.equity_curve.extend(recent[-64:])
        self._metrics.equity_digest = digest
        self._metrics.max_equity_drawdown = max_drawdown

    def record_challenge_start(self) -> None:
        self._metrics.challenge_starts += 1

    def record_challenge_pass(self) -> None:
        self._metrics.challenge_passes += 1

    def record_challenge_failure(self, reason: str) -> None:
        self._metrics.challenge_failures[reason] += 1

    def record_funded_activation(self) -> None:
        self._metrics.funded_activations += 1

    def record_rule_breach(self, rule: str) -> None:
        self._metrics.rule_breaches[rule] += 1

    def record_payout_requested(self) -> None:
        self._metrics.payouts_requested += 1

    def record_payout_approved(self) -> None:
        self._metrics.payouts_approved += 1

    def record_payout_denied(self) -> None:
        self._metrics.payouts_denied += 1

    def record_payout_received(self) -> None:
        self._metrics.payouts_received += 1

    def record_scaling(self) -> None:
        self._metrics.scaling_events += 1

    def record_cash_flow(self, event: dict[str, Any]) -> None:
        self._metrics.cash_flow_events.append(event)

    def record_system_metrics(
        self,
        events_processed: int = 1,
        cpu_pct: float | None = None,
        memory_mb: int | None = None,
        latency_us: int | None = None,
        account_skew_us: int | None = None,
    ) -> None:
        self._metrics.event_count += events_processed
        if cpu_pct is not None:
            self._metrics.cpu_samples.append(cpu_pct)
        if memory_mb is not None:
            self._metrics.memory_samples.append(memory_mb)
        if latency_us is not None:
            self._metrics.latency_samples.append(latency_us)
        if account_skew_us is not None:
            self._metrics.account_skew_samples.append(account_skew_us)

    def record_checkpoint(self) -> None:
        self._metrics.checkpoint_count += 1

    def record_fault(self) -> None:
        self._metrics.fault_count += 1

    def record_duplicate_avoided(self) -> None:
        self._metrics.duplicate_avoided += 1

    def add_warning(self, warning: str) -> None:
        if warning not in self._warnings and len(self._warnings) < 64:
            self._warnings.append(warning)

    def set_timing(self, start: datetime, end: datetime) -> None:
        self._metrics.start_time = start
        self._metrics.end_time = end

    def generate_report(self) -> SimulatorReport:
        """Generate complete SimulatorReport from accumulated metrics."""
        now = datetime.now(UTC)
        start = self._metrics.start_time or now
        end = self._metrics.end_time or now

        # Trading performance
        trading = self._calculate_trading_performance()

        # Prop firm performance
        prop_firm = self._calculate_prop_firm_performance()

        # Business performance
        business = self._calculate_business_performance()

        # System performance
        system = self._calculate_system_performance(start, end)

        report = SimulatorReport(
            report_id="0" * 64,  # Placeholder, will be recomputed
            simulator_id=self._simulator_id,
            config_digest=self._config_digest,
            generated_at=now,
            simulation_start=start,
            simulation_end=end,
            virtual_duration_seconds=int((end - start).total_seconds()),
            real_duration_seconds=int((end - start).total_seconds()),
            trading=trading,
            prop_firm=prop_firm,
            business=business,
            system=system,
            warnings=tuple(self._warnings),
            account_drawdown=self.account_drawdown,
            account_stages=self.account_stages,
            open_positions=self.open_positions,
            balances=self.balances,
        )

        # Compute and set report_id
        report = SimulatorReport(**{**report.model_dump(), "report_id": report_digest(report)})

        return report

    def _calculate_trading_performance(self) -> TradingPerformance:
        """Calculate trading performance metrics."""
        trades = self._metrics.trades
        if not trades:
            return TradingPerformance(
                net_pnl=Decimal(0),
                gross_pnl=Decimal(0),
                win_rate=Decimal(0),
                max_drawdown=self._metrics.max_equity_drawdown,
                expectancy=Decimal(0),
                total_trades=0,
                winning_trades=0,
                losing_trades=0,
                avg_win=Decimal(0),
                avg_loss=Decimal(0),
                largest_win=Decimal(0),
                largest_loss=Decimal(0),
                equity_curve_digest=self._compute_equity_digest(),
            )

        winning = [t for t in trades if t["is_win"]]
        losing = [t for t in trades if not t["is_win"]]

        net_pnl: Decimal = sum((Decimal(str(t["pnl"])) for t in trades), Decimal(0))
        gross_pnl: Decimal = sum((abs(Decimal(str(t["pnl"]))) for t in trades), Decimal(0))
        win_rate: Decimal = Decimal(len(winning)) / Decimal(len(trades)) if trades else Decimal(0)

        wins = [Decimal(str(t["pnl"])) for t in winning]
        losses = [Decimal(str(t["pnl"])) for t in losing]

        avg_win: Decimal = sum(wins, Decimal(0)) / Decimal(len(wins)) if wins else Decimal(0)
        avg_loss: Decimal = sum(losses, Decimal(0)) / Decimal(len(losses)) if losses else Decimal(0)
        largest_win: Decimal = max(wins) if wins else Decimal(0)
        largest_loss: Decimal = min(losses) if losses else Decimal(0)

        # Profit factor
        gross_profit: Decimal = sum(wins, Decimal(0)) if wins else Decimal(0)
        gross_loss_val: Decimal = abs(sum(losses, Decimal(0))) if losses else Decimal(1)
        profit_factor: Decimal | None = (
            (gross_profit / gross_loss_val) if gross_loss_val > 0 else None
        )

        # Expectancy
        expectancy = (avg_win * win_rate) + (avg_loss * (Decimal(1) - win_rate))

        # Max drawdown from equity curve
        max_dd = self._metrics.max_equity_drawdown

        return TradingPerformance(
            net_pnl=net_pnl,
            gross_pnl=gross_pnl,
            total_slippage=sum((t["slippage"] for t in trades), Decimal(0)),
            win_rate=win_rate,
            profit_factor=profit_factor,
            max_drawdown=max_dd,
            expectancy=expectancy,
            total_trades=len(trades),
            winning_trades=len(winning),
            losing_trades=len(losing),
            avg_win=avg_win,
            avg_loss=avg_loss,
            largest_win=largest_win,
            largest_loss=largest_loss,
            equity_curve_digest=self._compute_equity_digest(),
        )

    def _calculate_prop_firm_performance(self) -> PropFirmPerformance:
        """Calculate prop firm specific metrics."""
        total_challenges = self._metrics.challenge_starts
        pass_rate = (
            Decimal(self._metrics.challenge_passes) / Decimal(total_challenges)
            if total_challenges > 0
            else Decimal(0)
        )

        # Average time to pass (simplified)
        avg_time_to_pass = None  # Would need timestamp tracking

        # Funded survival rate
        survival_rate = Decimal(0)
        if self._metrics.funded_activations > 0:
            # Would need termination tracking
            survival_rate = Decimal(1)  # Placeholder

        return PropFirmPerformance(
            challenge_pass_rate=pass_rate,
            avg_time_to_pass_days=avg_time_to_pass,
            failure_reasons=dict(self._metrics.challenge_failures),
            funded_account_survival_rate=survival_rate,
            rule_breaches=dict(self._metrics.rule_breaches),
            payout_frequency=None,  # Would need time-series
            scaling_outcomes={},
            accounts_evaluated=total_challenges,
            accounts_funded=self._metrics.funded_activations,
            accounts_terminated=0,  # Would need tracking
        )

    def _calculate_business_performance(self) -> BusinessPerformance:
        """Calculate business/economic performance."""
        total_fees = Decimal(0)
        total_payouts = Decimal(0)
        challenge_fees = Decimal(0)
        reset_fees = Decimal(0)
        activation_fees = Decimal(0)
        subscription_costs = Decimal(0)
        commissions = Decimal(0)
        swaps = Decimal(0)
        realized_profits = Decimal(0)

        for event in self._metrics.cash_flow_events:
            flow_type = event.get("flow_type", "")
            amount = Decimal(str(event.get("amount", 0)))

            if flow_type in (
                "challenge_fee",
                "reset_fee",
                "activation_fee",
                "subscription_cost",
                "scaling_fee",
            ):
                total_fees += abs(amount)
                if flow_type == "challenge_fee":
                    challenge_fees += abs(amount)
                elif flow_type == "reset_fee":
                    reset_fees += abs(amount)
                elif flow_type == "activation_fee":
                    activation_fees += abs(amount)
                elif flow_type == "subscription_cost":
                    subscription_costs += abs(amount)
            elif flow_type == "payout_received":
                total_payouts += amount
            elif flow_type == "commission":
                commissions += abs(amount)
            elif flow_type == "swap":
                swaps += abs(amount)
            elif flow_type == "trading_pnl":
                realized_profits += amount

        net_cash_flow = total_payouts - total_fees - commissions - swaps
        return_on_fees = (net_cash_flow / total_fees * 100) if total_fees > 0 else None

        return BusinessPerformance(
            total_fees_spent=total_fees,
            total_payouts_received=total_payouts,
            net_cash_flow=net_cash_flow,
            return_on_fees=return_on_fees,
            cost_recovery_period_days=None,
            challenge_fees=challenge_fees,
            reset_fees=reset_fees,
            activation_fees=activation_fees,
            subscription_costs=subscription_costs,
            commissions_paid=commissions,
            swaps_paid=swaps,
            nominal_funded_capital=Decimal(0),
            realized_trading_profits=realized_profits,
            actual_cash_received=total_payouts,
        )

    def _calculate_system_performance(self, start: datetime, end: datetime) -> SystemPerformance:
        """Calculate system performance metrics."""
        duration = (end - start).total_seconds()
        throughput = Decimal(self._metrics.event_count) / Decimal(max(duration, 1))

        cpu_avg = (
            sum(self._metrics.cpu_samples) / len(self._metrics.cpu_samples)
            if self._metrics.cpu_samples
            else 0
        )
        memory_max = max(self._metrics.memory_samples) if self._metrics.memory_samples else 0

        def percentile(samples: list[int], p: float) -> int:
            if not samples:
                return 0
            sorted_samples = sorted(samples)
            idx = int(len(sorted_samples) * p)
            return sorted_samples[min(idx, len(sorted_samples) - 1)]

        latency_p50 = percentile(self._metrics.latency_samples, 0.50)
        latency_p95 = percentile(self._metrics.latency_samples, 0.95)
        latency_p99 = percentile(self._metrics.latency_samples, 0.99)

        skew_p99 = (
            percentile(self._metrics.account_skew_samples, 0.99)
            if self._metrics.account_skew_samples
            else 0
        )

        return SystemPerformance(
            replay_throughput_events_per_sec=throughput,
            cpu_usage_pct=Decimal(str(cpu_avg)),
            memory_usage_mb=memory_max,
            disk_io_mb=0,  # Would need I/O tracking
            execution_latency_p50_us=latency_p50,
            execution_latency_p95_us=latency_p95,
            execution_latency_p99_us=latency_p99,
            account_execution_skew_us=skew_p99,
            recovery_outcomes={},
            duplicate_processing_avoided=self._metrics.duplicate_avoided,
            checkpoint_count=self._metrics.checkpoint_count,
            fault_injections=self._metrics.fault_count,
        )

    def _compute_equity_digest(self) -> str:
        """Compute digest of equity curve for verification."""
        return self._metrics.equity_digest

    def generate_dashboard_snapshot(self) -> DashboardSnapshot:
        """Generate DashboardSnapshot for visualization (reuses existing Dashboard models)."""
        # This would create a DashboardSnapshot from the metrics
        # Simplified for now - real implementation would populate all fields
        now = datetime.now(UTC)
        return DashboardSnapshot(
            generated_at=now,
            accounts=(),
            modules=(),
            rules=(),
            strategies=(),
            coverage=(),
            portfolio_exposure_risk=None,
            execution=ExecutionView(status="offline_fixture", provenance="synthetic_fixture"),
            performance=PerformanceView(provenance="synthetic_fixture"),
        )

    def export_json(self, path: Path, include_sections: list[ReportSection] | None = None) -> None:
        """Export report as JSON file."""
        report = self.generate_report()
        data = report.model_dump(mode="json")

        if include_sections:
            # Filter sections (simplified)
            pass

        path.write_text(json.dumps(data, indent=2))

    def export_summary(self, path: Path) -> None:
        """Export human-readable summary."""
        report = self.generate_report()
        lines = [
            f"Simulation Report: {report.report_id[:16]}...",
            f"Simulator: {report.simulator_id}",
            f"Period: {report.simulation_start} to {report.simulation_end}",
            f"Virtual Duration: {report.virtual_duration_seconds}s",
            f"Real Duration: {report.real_duration_seconds}s",
            "",
            "=== Trading Performance ===",
            f"Net P&L: {report.trading.net_pnl}",
            f"Win Rate: {report.trading.win_rate:.2%}",
            f"Profit Factor: {report.trading.profit_factor or 'N/A'}",
            f"Max Drawdown: {report.trading.max_drawdown:.2%}",
            f"Expectancy: {report.trading.expectancy}",
            f"Total Trades: {report.trading.total_trades}",
            "",
            "=== Prop Firm Performance ===",
            f"Challenge Pass Rate: {report.prop_firm.challenge_pass_rate:.2%}",
            f"Challenges Started: {report.prop_firm.accounts_evaluated}",
            f"Accounts Funded: {report.prop_firm.accounts_funded}",
            f"Failure Reasons: {report.prop_firm.failure_reasons}",
            f"Rule Breaches: {report.prop_firm.rule_breaches}",
            "",
            "=== Business Performance ===",
            f"Total Fees: {report.business.total_fees_spent}",
            f"Total Payouts: {report.business.total_payouts_received}",
            f"Net Cash Flow: {report.business.net_cash_flow}",
            f"ROI on Fees: {report.business.return_on_fees or 'N/A'}%",
            "",
            "=== System Performance ===",
            f"Throughput: {report.system.replay_throughput_events_per_sec:.0f} events/s",
            f"CPU: {report.system.cpu_usage_pct:.1f}%",
            f"Memory: {report.system.memory_usage_mb} MB",
            f"Latency p50/p95/p99: {report.system.execution_latency_p50_us}/{report.system.execution_latency_p95_us}/{report.system.execution_latency_p99_us} µs",
            f"Account Skew p99: {report.system.account_execution_skew_us} µs",
            f"Checkpoints: {report.system.checkpoint_count}",
            f"Faults Injected: {report.system.fault_injections}",
            f"Duplicate Processing Avoided: {report.system.duplicate_processing_avoided}",
        ]

        if report.warnings:
            lines.extend(["", "=== Warnings ==="] + list(report.warnings))

        path.write_text("\n".join(lines))


def create_reporter_from_config(config: SimulatorConfig) -> SimulationReporter:
    """Factory to create reporter from simulator config."""
    from trishul.simulator.contracts import config_digest

    return SimulationReporter(
        simulator_id=config.simulator_id,
        config_digest=config_digest(config),
    )
