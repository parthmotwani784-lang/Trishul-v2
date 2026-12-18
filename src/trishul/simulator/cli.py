"""Command-line interface for the Prop Firm Simulator."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import click

from trishul.contracts.types import Identifier
from trishul.simulator.contracts import (
    ExecutionScenario,
    ExecutionScenarioType,
)
from trishul.simulator.multi_account import (
    STANDARD_PROFILES,
    create_account_binding,
    create_simulator_config_from_scenario,
    create_standard_scenarios,
)
from trishul.simulator.orchestrator import run_simulation_from_scenario


@click.group()  # type: ignore[untyped-decorator]
@click.version_option(version="0.1.0")  # type: ignore[untyped-decorator]
def cli() -> None:
    """TRISHUL V2 Prop Firm Simulator - Offline simulation and testing environment."""
    pass


@cli.command()  # type: ignore[untyped-decorator]
@click.option("--scenario", type=click.Choice(["single", "mixed_5", "mixed_10", "mixed_25", "mixed_50", "mixed_100"]), default="single")  # type: ignore[untyped-decorator]
@click.option("--profile", type=click.Choice(list(STANDARD_PROFILES.keys())), default="one_step_10k")  # type: ignore[untyped-decorator]
@click.option("--seed", type=int, default=0)  # type: ignore[untyped-decorator]
@click.option("--data-root", type=click.Path(path_type=Path), default=Path("./data"))  # type: ignore[untyped-decorator]
@click.option("--output-root", type=click.Path(path_type=Path), default=Path("./output"))  # type: ignore[untyped-decorator]
@click.option("--start-date", type=str, default="2024-01-01")  # type: ignore[untyped-decorator]
@click.option("--end-date", type=str, default="2024-12-31")  # type: ignore[untyped-decorator]
@click.option("--execution-scenario", type=click.Choice([e.value for e in ExecutionScenarioType]), default="nominal")  # type: ignore[untyped-decorator]
def run(
    scenario: str,
    profile: str,
    seed: int,
    data_root: Path,
    output_root: Path,
    start_date: str,
    end_date: str,
    execution_scenario: str,
) -> None:
    """Run a simulation scenario."""
    scenarios = create_standard_scenarios()

    if scenario == "single":
        # Create single account scenario from profile
        profile_obj = STANDARD_PROFILES[profile]
        binding = create_account_binding(f"{profile}_001", profile_obj, Identifier(f"acc_{profile}_001"))
        from trishul.simulator.multi_account import MultiAccountScenario
        sim_scenario = MultiAccountScenario(
            scenario_id=Identifier(f"single_{profile}"),
            name=f"Single Account: {profile_obj.name}",
            description=f"Single {profile_obj.name} account",
            accounts=(binding,),
            instruments=("XAUUSD", "EURUSD", "GBPUSD"),
            start_date=datetime.fromisoformat(start_date).replace(tzinfo=UTC),
            end_date=datetime.fromisoformat(end_date).replace(tzinfo=UTC),
            execution_scenario=ExecutionScenario(scenario_type=ExecutionScenarioType(execution_scenario)),
        )
    else:
        sim_scenario = scenarios[scenario]

    click.echo(f"Running scenario: {sim_scenario.name}")
    click.echo(f"Accounts: {len(sim_scenario.accounts)}")
    click.echo(f"Date range: {sim_scenario.start_date.date()} to {sim_scenario.end_date.date()}")

    result = run_simulation_from_scenario(
        sim_scenario,
        simulator_id=f"sim_{scenario}_{seed}",
        data_root=data_root,
        output_root=output_root,
        seed=seed,
    )

    if result.success:
        click.echo(f"Simulation completed in {result.duration_seconds:.2f}s")
        click.echo(f"Report ID: {result.report.report_id[:16]}...")

        # Print summary
        report = result.report
        click.echo(f"\nTrading: Net P&L={report.trading.net_pnl}, Win Rate={report.trading.win_rate:.2%}")
        click.echo(f"Prop Firm: Pass Rate={report.prop_firm.challenge_pass_rate:.2%}")
        click.echo(f"Business: Net Cash Flow={report.business.net_cash_flow}")
        click.echo(f"System: Throughput={report.system.replay_throughput_events_per_sec:.0f} events/s")

        # Save report
        output_root.mkdir(parents=True, exist_ok=True)
        report_path = output_root / f"report_{result.report.report_id[:16]}.json"
        report_path.write_text(result.report.model_dump_json(indent=2))
        click.echo(f"\nReport saved to: {report_path}")
    else:
        click.echo(f"Simulation failed: {result.error}", err=True)
        sys.exit(1)


@cli.command()  # type: ignore[untyped-decorator]
@click.option("--output", type=click.Path(path_type=Path), default=Path("./simulator_config.json"))  # type: ignore[untyped-decorator]
@click.option("--scenario", type=click.Choice(["single", "mixed_5", "mixed_10", "mixed_25", "mixed_50", "mixed_100"]), default="mixed_10")  # type: ignore[untyped-decorator]
@click.option("--profile", type=click.Choice(list(STANDARD_PROFILES.keys())), default="one_step_10k")  # type: ignore[untyped-decorator]
@click.option("--seed", type=int, default=42)  # type: ignore[untyped-decorator]
def generate_config(output: Path, scenario: str, profile: str, seed: int) -> None:
    """Generate a simulator configuration file."""
    scenarios = create_standard_scenarios()

    if scenario == "single":
        profile_obj = STANDARD_PROFILES[profile]
        binding = create_account_binding(f"{profile}_001", profile_obj, Identifier(f"acc_{profile}_001"))
        from trishul.simulator.multi_account import MultiAccountScenario
        sim_scenario = MultiAccountScenario(
            scenario_id=Identifier(f"single_{profile}"),
            name=f"Single Account: {profile_obj.name}",
            description=f"Single {profile_obj.name} account",
            accounts=(binding,),
            instruments=("XAUUSD", "EURUSD", "GBPUSD"),
            start_date=datetime(2024, 1, 1, tzinfo=UTC),
            end_date=datetime(2024, 12, 31, tzinfo=UTC),
        )
    else:
        sim_scenario = scenarios[scenario]

    config = create_simulator_config_from_scenario(
        sim_scenario,
        Identifier(f"sim_{scenario}_{seed}"),
        Path("./data"),
        Path("./output"),
        seed,
    )

    output.write_text(config.model_dump_json(indent=2))
    click.echo(f"Configuration saved to: {output}")


@cli.command()  # type: ignore[untyped-decorator]
@click.argument("report_path", type=click.Path(exists=True, path_type=Path))  # type: ignore[untyped-decorator]
def show_report(report_path: Path) -> None:
    """Display a simulation report summary."""
    data = json.loads(report_path.read_text())

    click.echo(f"Report ID: {data.get('report_id', 'N/A')[:16]}...")
    click.echo(f"Simulator: {data.get('simulator_id', 'N/A')}")
    click.echo(f"Generated: {data.get('generated_at', 'N/A')}")
    click.echo(f"Virtual Duration: {data.get('virtual_duration_seconds', 0)}s")
    click.echo(f"Real Duration: {data.get('real_duration_seconds', 0)}s")

    trading = data.get("trading", {})
    click.echo("\n=== Trading ===")
    click.echo(f"  Net P&L: {trading.get('net_pnl', 'N/A')}")
    click.echo(f"  Win Rate: {trading.get('win_rate', 'N/A')}")
    click.echo(f"  Profit Factor: {trading.get('profit_factor', 'N/A')}")
    click.echo(f"  Max Drawdown: {trading.get('max_drawdown', 'N/A')}")
    click.echo(f"  Total Trades: {trading.get('total_trades', 'N/A')}")

    prop = data.get("prop_firm", {})
    click.echo("\n=== Prop Firm ===")
    click.echo(f"  Challenge Pass Rate: {prop.get('challenge_pass_rate', 'N/A')}")
    click.echo(f"  Accounts Evaluated: {prop.get('accounts_evaluated', 'N/A')}")
    click.echo(f"  Accounts Funded: {prop.get('accounts_funded', 'N/A')}")

    business = data.get("business", {})
    click.echo("\n=== Business ===")
    click.echo(f"  Total Fees: {business.get('total_fees_spent', 'N/A')}")
    click.echo(f"  Total Payouts: {business.get('total_payouts_received', 'N/A')}")
    click.echo(f"  Net Cash Flow: {business.get('net_cash_flow', 'N/A')}")

    system = data.get("system", {})
    click.echo("\n=== System ===")
    click.echo(f"  Throughput: {system.get('replay_throughput_events_per_sec', 'N/A')} events/s")
    click.echo(f"  CPU: {system.get('cpu_usage_pct', 'N/A')}%")
    click.echo(f"  Memory: {system.get('memory_usage_mb', 'N/A')} MB")


@cli.command()  # type: ignore[untyped-decorator]
def list_profiles() -> None:
    """List available account profiles."""
    click.echo("Standard Account Profiles:")
    for key, profile in STANDARD_PROFILES.items():
        click.echo(f"  {key}: {profile.name}")
        click.echo(f"    Type: {profile.challenge_type.value}")
        click.echo(f"    Size: {profile.account_size} {profile.currency}")
        click.echo(f"    Fee: {profile.fee_schedule.challenge_fee if profile.fee_schedule else 'N/A'}")


@cli.command()  # type: ignore[untyped-decorator]
def list_scenarios() -> None:
    """List available multi-account scenarios."""
    scenarios = create_standard_scenarios()
    click.echo("Standard Multi-Account Scenarios:")
    for key, scenario in scenarios.items():
        click.echo(f"  {key}: {scenario.name}")
        click.echo(f"    Accounts: {len(scenario.accounts)}")
        click.echo(f"    Instruments: {len(scenario.instruments)}")
        click.echo(f"    Date Range: {scenario.start_date.date()} to {scenario.end_date.date()}")


if __name__ == "__main__":
    cli()