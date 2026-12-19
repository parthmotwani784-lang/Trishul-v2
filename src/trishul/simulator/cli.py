"""Command-line entry point for provisioned offline replay."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from trishul.contracts.types import Identifier
from trishul.simulator.checkpoint import CheckpointManager
from trishul.simulator.contracts import SimulatorConfig
from trishul.simulator.multi_account import (
    STANDARD_PROFILES,
    MultiAccountScenario,
    create_account_binding,
    create_simulator_config_from_scenario,
    create_standard_scenarios,
)
from trishul.simulator.orchestrator import SimulatorOrchestrator


def cli() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--config", type=Path, required=True)
    run.add_argument("--resume", type=Path)
    run.add_argument("--max-events", type=int)
    show = commands.add_parser("show-report")
    show.add_argument("report", type=Path)
    generate = commands.add_parser("generate-config")
    generate.add_argument("--output", type=Path, default=Path("simulator_config.json"))
    generate.add_argument("--scenario", default="mixed_10")
    generate.add_argument("--profile", choices=tuple(STANDARD_PROFILES), default="one_step_10k")
    generate.add_argument("--seed", type=int, default=42)
    commands.add_parser("list-profiles")
    commands.add_parser("list-scenarios")
    args = parser.parse_args()
    if args.command == "list-profiles":
        for key, profile in STANDARD_PROFILES.items():
            print(key, profile.name)
    elif args.command == "list-scenarios":
        for key, scenario in create_standard_scenarios().items():
            print(key, scenario.name)
    elif args.command == "generate-config":
        if args.scenario == "single":
            profile = STANDARD_PROFILES[args.profile]
            account = create_account_binding("fixture", profile, Identifier("acc_fixture"))
            scenario = MultiAccountScenario(
                scenario_id=Identifier("single_fixture"),
                name=profile.name,
                description=profile.name,
                accounts=(account,),
                instruments=("XAUUSD", "EURUSD", "GBPUSD"),
                start_date=datetime(2024, 1, 1, tzinfo=UTC),
                end_date=datetime(2024, 12, 31, tzinfo=UTC),
            )
        else:
            scenarios = create_standard_scenarios()
            if args.scenario not in scenarios:
                generate.error("unknown simulator scenario")
            scenario = scenarios[args.scenario]
        config = create_simulator_config_from_scenario(
            scenario,
            Identifier(f"sim_{args.scenario}_{args.seed}"),
            Path("data"),
            Path("output"),
            args.seed,
        )
        args.output.write_text(config.model_dump_json(indent=2), encoding="utf-8")
    elif args.command == "show-report":
        print(json.dumps(json.loads(args.report.read_bytes()), indent=2))
    else:
        config = SimulatorConfig.model_validate_json(args.config.read_bytes())
        restart = (
            CheckpointManager(args.resume.parent).load_checkpoint(args.resume)
            if args.resume
            else None
        )
        result = SimulatorOrchestrator(config).run(checkpoint=restart, max_events=args.max_events)
        if not result.success:
            parser.exit(1, f"{result.error}\n")
        report = result.report.model_dump(mode="json")
        report["checkpoint"] = (
            str(
                config.output_root
                / "checkpoints"
                / f"checkpoint_{result.checkpoints[-1].checkpoint_id[:16]}.json.gz"
            )
            if result.checkpoints
            else None
        )
        print(json.dumps(report))


if __name__ == "__main__":
    cli()
