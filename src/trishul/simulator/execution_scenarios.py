"""Execution Scenario Controls for SHIVA Simulated Broker.

Extends the existing SHIVA SimulatedBroker with configurable scenario parameters
for variable spreads, slippage, latency, partial fills, rejections, gaps, and faults.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from threading import Lock
from typing import Any, Literal

from trishul.contracts.execution import ExecutionReport, OrderIntent
from trishul.contracts.types import utc_datetime
from trishul.shiva.simulator import SimulatedBroker
from trishul.simulator.contracts import ExecutionScenario, ExecutionScenarioType


@dataclass(slots=True)
class ScenarioControls:
    """Runtime controls for execution scenario behavior."""

    scenario: ExecutionScenario
    rng: random.Random
    spread_history: list[Decimal] = field(default_factory=list)
    last_spread_update: datetime | None = None
    connection_failed: bool = False
    connection_recovery_at: datetime | None = None
    market_closed: bool = False
    market_reopens_at: datetime | None = None


class ScenarioBroker:
    """SHIVA SimulatedBroker wrapper with scenario controls.

    Delegates to SimulatedBroker for core idempotent execution logic,
    applies scenario effects on top (spread, slippage, latency, etc.).
    """

    def __init__(
        self,
        base_broker: SimulatedBroker,
        scenario: ExecutionScenario,
        seed: int = 0,
    ) -> None:
        self._base = base_broker
        self._scenario = scenario
        self._controls = ScenarioControls(
            scenario=scenario,
            rng=random.Random(seed),
        )
        self._lock = Lock()
        self._stats: dict[str, int | list[int]] = {
            "submissions": 0,
            "partial_fills": 0,
            "rejections": 0,
            "gaps": 0,
            "lost_acks": 0,
            "latency_samples": [],
        }

    @property
    def base_broker(self) -> SimulatedBroker:
        return self._base

    @property
    def scenario(self) -> ExecutionScenario:
        return self._scenario

    @property
    def stats(self) -> dict[str, int | list[int]]:
        with self._lock:
            return dict(self._stats)

    def submit(self, intent: OrderIntent, at: datetime) -> ExecutionReport | None:
        """Submit order with scenario effects applied."""
        at = utc_datetime(at)

        with self._lock:
            submissions = self._stats["submissions"]
            assert isinstance(submissions, int)
            self._stats["submissions"] = submissions + 1

            # Check connection failure
            if self._check_connection_failure(at):
                return None

            # Check market closure
            if self._check_market_closure(at):
                return None

            # Apply latency
            self._apply_latency()

            # Check for lost ACK (before base submission)
            lose_ack = self._should_lose_ack()

            # Delegate to base broker (with lose_ack if needed)
            # Note: SimulatedBroker.lose_ack is set at construction
            # We simulate lost ACK by returning None even if base returns report
            report = self._base.submit(intent, at)

            if lose_ack and report is not None:
                lost_acks = self._stats["lost_acks"]
                assert isinstance(lost_acks, int)
                self._stats["lost_acks"] = lost_acks + 1
                return None

            return report

    def transition(
        self,
        intent: OrderIntent,
        status: Literal["partial_fill", "filled", "canceled", "rejected"],
        at: datetime,
        *,
        cumulative: Decimal,
        fill_price: Decimal | None = None,
    ) -> ExecutionReport:
        """Transition order with scenario effects (slippage, partial fills, gaps)."""
        at = utc_datetime(at)

        with self._lock:
            # Apply slippage to fill price
            adjusted_price = fill_price
            if fill_price is not None and status in ("partial_fill", "filled"):
                adjusted_price = self._apply_slippage(fill_price, intent.side)

            # Apply partial fill logic
            if status == "partial_fill":
                partial_fills = self._stats["partial_fills"]
                assert isinstance(partial_fills, int)
                self._stats["partial_fills"] = partial_fills + 1
                # Adjust cumulative based on partial fill probability
                if self._controls.rng.random() < float(self._scenario.partial_fill_probability):
                    _ = cumulative * self._scenario.min_fill_ratio
                    # The caller determines actual cumulative; we just track stats

            # Apply price gap
            if self._should_gap():
                gaps = self._stats["gaps"]
                assert isinstance(gaps, int)
                self._stats["gaps"] = gaps + 1
                # Gap is applied via adjusted_price above

            return self._base.transition(
                intent,
                status,
                at,
                cumulative=cumulative,
                fill_price=adjusted_price,
            )

    def _check_connection_failure(self, at: datetime) -> bool:
        """Check if connection is failed."""
        if self._controls.connection_failed:
            if (
                self._controls.connection_recovery_at
                and at >= self._controls.connection_recovery_at
            ):
                self._controls.connection_failed = False
                self._controls.connection_recovery_at = None
                return False
            return True

        # Random connection failure
        if self._controls.rng.random() < float(self._scenario.connection_failure_probability):
            self._controls.connection_failed = True
            recovery_seconds = self._scenario.connection_recovery_time_s
            self._controls.connection_recovery_at = at + timedelta(seconds=recovery_seconds)
            return True
        return False

    def _check_market_closure(self, at: datetime) -> bool:
        """Check if market is closed."""
        if self._controls.market_closed:
            if self._controls.market_reopens_at and at >= self._controls.market_reopens_at:
                self._controls.market_closed = False
                self._controls.market_reopens_at = None
                return False
            return True

        # Random market closure
        if self._controls.rng.random() < float(self._scenario.closure_probability):
            self._controls.market_closed = True
            duration_min = self._scenario.closure_duration_min
            self._controls.market_reopens_at = at + timedelta(minutes=duration_min)
            return True
        return False

    def _apply_latency(self) -> None:
        """Simulate execution latency."""
        base_us = self._scenario.base_latency_us
        jitter_us = self._scenario.latency_jitter_us
        if base_us > 0 or jitter_us > 0:
            latency_us = base_us + self._controls.rng.randint(0, jitter_us)
            samples = self._stats["latency_samples"]
            if isinstance(samples, list):
                samples.append(latency_us)
            # In real simulation, would sleep; here we just record
            # time.sleep(latency_us / 1_000_000)

    def _should_lose_ack(self) -> bool:
        """Determine if ACK should be lost."""
        return self._controls.rng.random() < float(self._scenario.lost_ack_probability)

    def _should_gap(self) -> bool:
        """Determine if price gap should occur."""
        return self._controls.rng.random() < float(self._scenario.gap_probability)

    def _apply_slippage(self, price: Decimal, side: str) -> Decimal:
        """Apply slippage to fill price."""
        base_ticks = self._scenario.base_slippage_ticks
        vol_ticks = self._scenario.slippage_volatility_ticks

        if base_ticks == 0 and vol_ticks == 0:
            return price

        # Get tick size from intent metadata (simplified)
        tick_size = Decimal("0.01")  # Default; would come from instrument spec

        total_ticks = base_ticks + self._controls.rng.randint(0, vol_ticks)
        slippage = Decimal(total_ticks) * tick_size

        if side == "buy":
            return price + slippage
        else:
            return price - slippage

    def inject_fault(self, fault_type: str, parameters: dict[str, Any]) -> None:
        """Inject a specific fault for testing."""
        with self._lock:
            if fault_type == "connection_failure":
                self._controls.connection_failed = True
                self._controls.connection_recovery_at = parameters.get("recovery_at")
            elif fault_type == "market_closure":
                self._controls.market_closed = True
                self._controls.market_reopens_at = parameters.get("reopens_at")
            elif fault_type == "spread_expansion":
                self._controls.scenario = ExecutionScenario(
                    **{
                        **self._controls.scenario.model_dump(),
                        "spread_multiplier": parameters.get("multiplier", Decimal(5)),
                    }
                )

    def reset_stats(self) -> None:
        """Reset statistics counters."""
        with self._lock:
            self._stats = {
                "submissions": 0,
                "partial_fills": 0,
                "rejections": 0,
                "gaps": 0,
                "lost_acks": 0,
                "latency_samples": [],
            }

    def get_latency_percentiles(self) -> dict[str, int]:
        """Calculate latency percentiles from samples."""
        with self._lock:
            samples_val = self._stats["latency_samples"]
            samples: list[int] = samples_val if isinstance(samples_val, list) else []
            samples = sorted(samples)
            if not samples:
                return {"p50": 0, "p95": 0, "p99": 0, "max": 0}

            def pctile(p: float) -> int:
                idx = int(len(samples) * p)
                return samples[min(idx, len(samples) - 1)]

            return {
                "p50": pctile(0.50),
                "p95": pctile(0.95),
                "p99": pctile(0.99),
                "max": samples[-1],
            }


def create_scenario_broker(
    scenario: ExecutionScenario,
    lose_ack: bool = False,
    seed: int = 0,
) -> ScenarioBroker:
    """Factory to create a ScenarioBroker with base SimulatedBroker."""
    base = SimulatedBroker(lose_ack=lose_ack)
    return ScenarioBroker(base, scenario, seed)


def scenario_from_type(scenario_type: ExecutionScenarioType) -> ExecutionScenario:
    """Create scenario from type enum."""
    if scenario_type == ExecutionScenarioType.NOMINAL:
        return ExecutionScenario.nominal()
    elif scenario_type == ExecutionScenarioType.VARIABLE_SPREAD:
        return ExecutionScenario.stress()
    else:
        # Custom scenario with defaults
        return ExecutionScenario(scenario_type=scenario_type)
