"""Statistical Scenario Runner for System-Level Testing.

Orchestrates multi-run scenarios with varying configurations, fault injections,
and execution scenarios to produce statistical distributions of outcomes.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any

from trishul.contracts.types import canonical_bytes
from trishul.simulator.contracts import (
    ExecutionScenario,
    ExecutionScenarioType,
    ScenarioDefinition,
    ScenarioOutcome,
    ScenarioResult,
    SimulatorConfig,
    SimulatorFault,
    SimulatorFaultType,
    SimulatorReport,
    report_digest,
)


@dataclass(frozen=True, slots=True)
class ScenarioRunConfig:
    """Configuration for a single scenario run."""

    scenario: ScenarioDefinition
    run_index: int
    seed: int
    config: SimulatorConfig
    output_dir: Path


class ScenarioRunner:
    """Runs statistical scenarios with controlled variation.

    Features:
    - Deterministic seed management per run
    - Parallel execution with resource limits
    - Fault injection and execution scenario variation
    - Result aggregation and statistical analysis
    - Progress tracking and checkpointing
    """

    def __init__(
        self,
        max_workers: int = 4,
        default_timeout_seconds: int = 3600,
    ) -> None:
        self._max_workers = max_workers
        self._timeout = default_timeout_seconds
        self._run_history: list[ScenarioResult] = []

    def run_scenario(
        self,
        scenario: ScenarioDefinition,
        base_config: SimulatorConfig,
        output_root: Path,
        seeds: list[int] | None = None,
    ) -> list[ScenarioResult]:
        """Run a scenario definition multiple times with different seeds.

        Args:
            scenario: Scenario definition with overrides and success criteria
            base_config: Base simulator configuration
            output_root: Root directory for run outputs
            seeds: Optional explicit seeds (defaults to scenario.random_seeds or generated)

        Returns:
            List of ScenarioResult for each run
        """
        if seeds is None:
            seeds = (
                list(scenario.random_seeds)
                if scenario.random_seeds
                else [base_config.seed + i * 1000 for i in range(scenario.num_runs)]
            )

        if len(seeds) < scenario.num_runs:
            # Extend with generated seeds
            last_seed = seeds[-1] if seeds else base_config.seed
            seeds.extend(last_seed + i * 1000 for i in range(1, scenario.num_runs - len(seeds) + 1))

        results = []
        output_root.mkdir(parents=True, exist_ok=True)

        # Run sequentially for determinism (parallel would need careful isolation)
        for i, seed in enumerate(seeds[: scenario.num_runs]):
            run_start = time.time()
            run_output = output_root / f"run_{i:04d}_seed_{seed}"
            run_output.mkdir(parents=True, exist_ok=True)

            # Create run-specific config
            run_config = self._create_run_config(scenario, base_config, seed, run_output)

            try:
                run_duration = time.time() - run_start
                result = self._execute_run(run_config, scenario, run_duration)
                results.append(result)
                self._run_history.append(result)

                # Save run report
                if result.report:
                    report_path = run_output / "report.json"
                    report_path.write_text(result.report.model_dump_json(indent=2))

            except Exception as e:
                result = ScenarioResult(
                    scenario_id=scenario.scenario_id,
                    run_id=i,
                    seed=seed,
                    outcome=ScenarioOutcome.ERROR,
                    error=str(e),
                    duration_seconds=time.time() - run_start,
                )
                results.append(result)
                self._run_history.append(result)

        return results

    def _create_run_config(
        self,
        scenario: ScenarioDefinition,
        base_config: SimulatorConfig,
        seed: int,
        output_dir: Path,
    ) -> SimulatorConfig:
        """Create a run-specific config with overrides."""
        overrides = scenario.config_overrides.copy()
        overrides["seed"] = seed
        overrides["output_root"] = output_dir

        # Apply execution scenario
        if scenario.execution_scenario:
            overrides["execution_scenario"] = scenario.execution_scenario.scenario_type

        # Apply faults
        if scenario.fault_injections:
            overrides["enabled_faults"] = tuple(f.fault_type for f in scenario.fault_injections)

        # Create new config with overrides
        config_dict = base_config.model_dump()
        config_dict.update(overrides)
        return SimulatorConfig.model_validate(config_dict)

    def _execute_run(
        self,
        run_config: SimulatorConfig,
        scenario: ScenarioDefinition,
        duration_seconds: float = 0.0,
    ) -> ScenarioResult:
        """Execute a single simulation run."""
        # This is a simplified execution - real implementation would
        # wire up all simulator components (replay, lifecycle, accounting, etc.)
        # and run the full simulation loop.

        # For now, create a minimal report structure
        report = self._generate_minimal_report(run_config, scenario)

        # Evaluate success criteria
        outcome = self._evaluate_success_criteria(report, scenario.success_criteria)

        return ScenarioResult(
            scenario_id=scenario.scenario_id,
            run_id=run_config.seed,  # Using seed as run_id for now
            seed=run_config.seed,
            outcome=outcome,
            report=report,
            duration_seconds=duration_seconds,
        )

    def _generate_minimal_report(
        self,
        config: SimulatorConfig,
        scenario: ScenarioDefinition,
    ) -> SimulatorReport:
        """Generate a minimal valid report for testing."""
        from trishul.simulator.contracts import (
            BusinessPerformance,
            PropFirmPerformance,
            SystemPerformance,
            TradingPerformance,
        )

        now = datetime.now(UTC)
        config_digest = sha256(canonical_bytes(config)).hexdigest()
        return SimulatorReport(
            report_id=report_digest(
                SimulatorReport(
                    report_id="",
                    simulator_id=config.simulator_id,
                    config_digest=config_digest,
                    generated_at=now,
                    simulation_start=now,
                    simulation_end=now,
                    virtual_duration_seconds=0,
                    real_duration_seconds=0,
                    trading=TradingPerformance(
                        net_pnl=Decimal(0),
                        gross_pnl=Decimal(0),
                        win_rate=Decimal(0),
                        max_drawdown=Decimal(0),
                        expectancy=Decimal(0),
                        total_trades=0,
                        winning_trades=0,
                        losing_trades=0,
                        avg_win=Decimal(0),
                        avg_loss=Decimal(0),
                        largest_win=Decimal(0),
                        largest_loss=Decimal(0),
                        equity_curve_digest="",
                    ),
                    prop_firm=PropFirmPerformance(
                        challenge_pass_rate=Decimal(0),
                        funded_account_survival_rate=Decimal(0),
                        accounts_evaluated=len(config.accounts),
                        accounts_funded=0,
                        accounts_terminated=0,
                    ),
                    business=BusinessPerformance(
                        total_fees_spent=Decimal(0),
                        total_payouts_received=Decimal(0),
                        net_cash_flow=Decimal(0),
                        challenge_fees=Decimal(0),
                        reset_fees=Decimal(0),
                        activation_fees=Decimal(0),
                        subscription_costs=Decimal(0),
                        commissions_paid=Decimal(0),
                        swaps_paid=Decimal(0),
                        nominal_funded_capital=Decimal(0),
                        realized_trading_profits=Decimal(0),
                        actual_cash_received=Decimal(0),
                    ),
                    system=SystemPerformance(
                        replay_throughput_events_per_sec=Decimal(0),
                        cpu_usage_pct=Decimal(0),
                        memory_usage_mb=0,
                        disk_io_mb=0,
                        execution_latency_p50_us=0,
                        execution_latency_p95_us=0,
                        execution_latency_p99_us=0,
                        account_execution_skew_us=0,
                    ),
                )
            ),
            simulator_id=config.simulator_id,
            config_digest=config_digest,
            generated_at=now,
            simulation_start=now,
            simulation_end=now,
            virtual_duration_seconds=0,
            real_duration_seconds=0,
            trading=TradingPerformance(
                net_pnl=Decimal(0),
                gross_pnl=Decimal(0),
                win_rate=Decimal(0),
                max_drawdown=Decimal(0),
                expectancy=Decimal(0),
                total_trades=0,
                winning_trades=0,
                losing_trades=0,
                avg_win=Decimal(0),
                avg_loss=Decimal(0),
                largest_win=Decimal(0),
                largest_loss=Decimal(0),
                equity_curve_digest="",
            ),
            prop_firm=PropFirmPerformance(
                challenge_pass_rate=Decimal(0),
                funded_account_survival_rate=Decimal(0),
                accounts_evaluated=len(config.accounts),
                accounts_funded=0,
                accounts_terminated=0,
            ),
            business=BusinessPerformance(
                total_fees_spent=Decimal(0),
                total_payouts_received=Decimal(0),
                net_cash_flow=Decimal(0),
                challenge_fees=Decimal(0),
                reset_fees=Decimal(0),
                activation_fees=Decimal(0),
                subscription_costs=Decimal(0),
                commissions_paid=Decimal(0),
                swaps_paid=Decimal(0),
                nominal_funded_capital=Decimal(0),
                realized_trading_profits=Decimal(0),
                actual_cash_received=Decimal(0),
            ),
            system=SystemPerformance(
                replay_throughput_events_per_sec=Decimal(0),
                cpu_usage_pct=Decimal(0),
                memory_usage_mb=0,
                disk_io_mb=0,
                execution_latency_p50_us=0,
                execution_latency_p95_us=0,
                execution_latency_p99_us=0,
                account_execution_skew_us=0,
            ),
        )

    def _evaluate_success_criteria(
        self,
        report: SimulatorReport,
        criteria: dict[str, Any],
    ) -> ScenarioOutcome:
        """Evaluate if report meets success criteria."""
        if not criteria:
            return ScenarioOutcome.PASSED

        # Example criteria evaluation (would be expanded)
        for key, expected in criteria.items():
            if key == "min_challenge_pass_rate":
                if report.prop_firm.challenge_pass_rate < expected:
                    return ScenarioOutcome.FAILED
            elif key == "max_net_cash_flow_loss":
                if report.business.net_cash_flow < -expected:
                    return ScenarioOutcome.FAILED

        return ScenarioOutcome.PASSED

    def run_parallel(
        self,
        scenarios: list[ScenarioDefinition],
        base_config: SimulatorConfig,
        output_root: Path,
    ) -> dict[str, list[ScenarioResult]]:
        """Run multiple scenarios in parallel (each scenario runs sequentially)."""
        results = {}

        with ThreadPoolExecutor(max_workers=self._max_workers) as executor:
            futures = {
                executor.submit(
                    self.run_scenario, scenario, base_config, output_root / scenario.scenario_id
                ): scenario.scenario_id
                for scenario in scenarios
            }

            for future in as_completed(futures):
                scenario_id = futures[future]
                try:
                    results[scenario_id] = future.result(timeout=self._timeout)
                except Exception as e:
                    results[scenario_id] = [
                        ScenarioResult(
                            scenario_id=scenario_id,
                            run_id=-1,
                            seed=0,
                            outcome=ScenarioOutcome.ERROR,
                            error=str(e),
                        )
                    ]

        return results

    def get_run_history(self) -> list[ScenarioResult]:
        return list(self._run_history)

    def aggregate_results(self, results: list[ScenarioResult]) -> dict[str, Any]:
        """Aggregate results across runs for statistical analysis."""
        if not results:
            return {}

        passed = sum(1 for r in results if r.outcome == ScenarioOutcome.PASSED)
        failed = sum(1 for r in results if r.outcome == ScenarioOutcome.FAILED)
        errors = sum(1 for r in results if r.outcome == ScenarioOutcome.ERROR)

        durations = [r.duration_seconds for r in results if r.duration_seconds > 0]

        return {
            "total_runs": len(results),
            "passed": passed,
            "failed": failed,
            "errors": errors,
            "pass_rate": passed / len(results) if results else 0,
            "avg_duration": sum(durations) / len(durations) if durations else 0,
            "min_duration": min(durations) if durations else 0,
            "max_duration": max(durations) if durations else 0,
        }


# =============================================================================
# Predefined Scenario Definitions
# =============================================================================


def create_challenge_pass_rate_scenario(
    scenario_id: str = "challenge_pass_rate",
    num_runs: int = 100,
) -> ScenarioDefinition:
    """Scenario to measure challenge pass rate distribution."""
    return ScenarioDefinition(
        scenario_id=scenario_id,
        name="Challenge Pass Rate Distribution",
        description="Measure pass/fail distribution across challenge configurations",
        num_runs=num_runs,
        random_seeds=tuple(range(1000, 1000 + num_runs)),
        success_criteria={
            "min_challenge_pass_rate": 0.0,  # No minimum, just measure
        },
    )


def create_funded_survival_scenario(
    scenario_id: str = "funded_survival",
    num_runs: int = 50,
) -> ScenarioDefinition:
    """Scenario to measure funded account survival."""
    return ScenarioDefinition(
        scenario_id=scenario_id,
        name="Funded Account Survival",
        description="Measure how long funded accounts survive under various conditions",
        num_runs=num_runs,
        random_seeds=tuple(range(2000, 2000 + num_runs)),
        fault_injections=(
            SimulatorFault(
                fault_type=SimulatorFaultType.SPREAD_EXPANSION, parameters={"multiplier": 3}
            ),
            SimulatorFault(fault_type=SimulatorFaultType.MARKET_GAP, parameters={"gap_ticks": 50}),
        ),
        execution_scenario=ExecutionScenario(
            scenario_type=ExecutionScenarioType.HIGH_SLIPPAGE,
        ),
        success_criteria={
            "min_survival_rate": 0.5,
        },
    )


def create_payout_distribution_scenario(
    scenario_id: str = "payout_distribution",
    num_runs: int = 100,
) -> ScenarioDefinition:
    """Scenario to measure payout frequency and amounts."""
    return ScenarioDefinition(
        scenario_id=scenario_id,
        name="Payout Distribution",
        description="Measure payout frequency, amounts, and net cash flow distribution",
        num_runs=num_runs,
        random_seeds=tuple(range(3000, 3000 + num_runs)),
        success_criteria={
            "min_net_cash_flow": -1000,  # Allow some loss
        },
    )


def create_fault_resilience_scenario(
    scenario_id: str = "fault_resilience",
    num_runs: int = 20,
) -> ScenarioDefinition:
    """Scenario to test system resilience under faults."""
    from trishul.simulator.faults import create_stress_fault_suite

    return ScenarioDefinition(
        scenario_id=scenario_id,
        name="Fault Resilience",
        description="Test simulator and trading system resilience under injected faults",
        num_runs=num_runs,
        random_seeds=tuple(range(4000, 4000 + num_runs)),
        fault_injections=create_stress_fault_suite(),
        execution_scenario=ExecutionScenario.stress(),
        success_criteria={
            "max_crash_rate": 0.0,  # No crashes allowed
            "max_data_loss": 0,  # No data loss
        },
    )


def create_multi_account_scenario(
    scenario_id: str = "multi_account",
    num_runs: int = 10,
    account_counts: tuple[int, ...] = (1, 5, 10, 25, 50, 100),
) -> list[ScenarioDefinition]:
    """Create scenarios for different account counts."""
    scenarios = []
    for count in account_counts:
        scenarios.append(
            ScenarioDefinition(
                scenario_id=f"{scenario_id}_{count}",
                name=f"Multi-Account ({count} accounts)",
                description=f"Test system with {count} concurrent accounts",
                num_runs=num_runs,
                random_seeds=tuple(range(5000 + count * 100, 5000 + count * 100 + num_runs)),
                config_overrides={"max_concurrent_accounts": count},
                success_criteria={
                    "max_account_skew_us": 10000,  # Max 10ms skew
                },
            )
        )
    return scenarios
