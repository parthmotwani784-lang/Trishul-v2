"""Night Backtester CLI — autonomous research cycle execution."""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from .contracts.research import Partition, ResearchBar, ResearchDataset
from .orchestrator import create_orchestrator
from .reporter import render_morning_report

DEFAULT_WORK_DIR = Path(".night_backtester")


def run(
    instrument: str = "EURUSD",
    timeframe: str = "M15",
    target: int = 1000,
    seed: int = 42,
    work_dir: Path = DEFAULT_WORK_DIR,
    cycle_id: str | None = None,
) -> None:
    """Run a full autonomous research cycle."""
    # Create synthetic dataset for testing
    bars = _generate_synthetic_bars(instrument, timeframe, 500, seed)
    manifest_hash = _compute_manifest_hash(bars, instrument, timeframe, seed)
    dataset = ResearchDataset(
        version=f"synthetic_{instrument}_{timeframe}_{datetime.now(UTC).strftime('%Y%m%d')}",
        instrument=instrument,
        timeframe=timeframe,
        partition=Partition.RESEARCH,
        start=bars[0].event_at,
        end=bars[-1].event_at,
        availability_cutoff=bars[-1].available_at,
        lineage="synthetic",
        manifest_hash=manifest_hash,
        bars=tuple(bars),
        session_gaps=(),
        decision_start=50,
    )

    print(f"Starting research cycle: {cycle_id or 'auto'}")
    print(f"Dataset: {dataset.version} ({len(bars)} bars)")
    print(f"Target candidates: {target}")
    print(f"Work directory: {work_dir}")
    print("Engine: V11 frozen (local)")

    orchestrator = create_orchestrator(
        dataset=dataset,
        cycle_id=cycle_id,
        target_candidates=target,
        use_mock_engines=False,
        use_v11_engine=True,
        use_mock_kaggle=False,
        rng_seed=seed,
        work_dir=work_dir,
    )

    try:
        report = orchestrator.run_cycle()
        _, html_path = render_morning_report(report, work_dir / "reports")

        print("\nResearch cycle completed")
        print(f"  Validated: {report.validated}")
        print(f"  Tested: {report.candidates_tested}")
        print(f"  Compute: {report.total_compute_seconds:.1f}s")
        print(f"  Report: {html_path}")
    except Exception as e:
        print(f"\nResearch cycle failed: {e}", file=sys.stderr)
        raise SystemExit(1) from e


def report(
    report_id: str,
    work_dir: Path = DEFAULT_WORK_DIR,
    format: str = "html",
) -> None:
    """View a previously generated morning report."""
    if Path(report_id).name != report_id or not report_id or report_id in {".", ".."}:
        raise SystemExit("Invalid report ID")
    report_path = work_dir / "reports" / f"{report_id}.{format}"
    if not report_path.exists():
        print(f"Report not found: {report_path}", file=sys.stderr)
        raise SystemExit(1)

    if format == "json":
        print(report_path.read_text(encoding="utf-8"))
    else:
        print(f"Open in browser: file://{report_path.absolute()}")


def list_reports(
    work_dir: Path = DEFAULT_WORK_DIR,
    limit: int = 20,
) -> None:
    """List available morning reports."""
    reports_dir = work_dir / "reports"
    if not reports_dir.exists():
        print("No reports directory found")
        return

    reports = sorted(reports_dir.glob("*.html"), reverse=True)[:limit]
    if not reports:
        print("No reports found")
        return

    for r in reports:
        print(r.stem)


def checkpoint(
    action: str,
    work_dir: Path = DEFAULT_WORK_DIR,
    keep: int = 50,
) -> None:
    """Manage pipeline checkpoints."""
    from .ports.persistence_impl import SQLiteCheckpointStore

    cp_store = SQLiteCheckpointStore(work_dir / "checkpoints" / "pipeline.sqlite")

    if action == "list":
        checkpoints = cp_store.list_checkpoints(limit=20)
        for cp in checkpoints:
            print(
                f"{cp.checkpoint_hash[:16]} | {cp.timestamp} | {cp.phase} | jobs: {cp.completed_count}"
            )
    elif action == "prune":
        removed = cp_store.prune_old(keep_latest=keep)
        print(f"Pruned {removed} old checkpoints")
    elif action == "show":
        latest = cp_store.load_latest()
        if latest:
            from pydantic import TypeAdapter

            from .contracts.checkpoint import PipelineCheckpoint

            print(TypeAdapter(PipelineCheckpoint).dump_json(latest, indent=2).decode())
        else:
            print("No checkpoints found")
    else:
        print(f"Unknown action: {action}", file=sys.stderr)
        raise SystemExit(1)

    cp_store.close()


def _generate_synthetic_bars(
    instrument: str, timeframe: str, count: int, seed: int
) -> list[ResearchBar]:
    """Generate deterministic synthetic bars for testing."""
    import random
    from decimal import Decimal

    rng = random.Random(seed)
    base_price = Decimal("1.1000")
    bars = []

    for i in range(count):
        # Simple random walk
        change = Decimal(str(rng.uniform(-0.001, 0.001)))
        base_price = max(Decimal("0.5"), base_price + change)

        Decimal("0.0001")
        high = base_price + Decimal(str(rng.uniform(0, 0.0005)))
        low = base_price - Decimal(str(rng.uniform(0, 0.0005)))
        open_ = base_price + Decimal(str(rng.uniform(-0.0003, 0.0003)))
        close = base_price + Decimal(str(rng.uniform(-0.0003, 0.0003)))

        # Clamp
        high = max(high, open_, close)
        low = min(low, open_, close)

        from datetime import timedelta

        period = 60 if timeframe == "H1" else int(timeframe[1:])
        event_at = datetime(2024, 1, 1, tzinfo=UTC) + timedelta(minutes=i * period)
        available_at = event_at + timedelta(seconds=1)

        bars.append(
            ResearchBar(
                event_at=event_at,
                available_at=available_at,
                open=open_,
                high=high,
                low=low,
                close=close,
                timeframe=timeframe,
                volume=Decimal(str(rng.randint(100, 10000))),
                volume_kind="tick",
            )
        )

    return bars


def _compute_manifest_hash(
    bars: list[ResearchBar], instrument: str, timeframe: str, seed: int
) -> str:
    """Compute SHA-256 manifest hash for dataset."""
    import hashlib

    # Create deterministic hash from bars content
    content = f"{instrument}:{timeframe}:{seed}:{len(bars)}:"
    for b in bars:
        content += f"{b.event_at.isoformat()}:{b.open}:{b.high}:{b.low}:{b.close}:{b.volume}:"
    return hashlib.sha256(content.encode()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description="TRISHUL V2 local synthetic research")
    commands = parser.add_subparsers(required=True, dest="command")
    launch = commands.add_parser("run")
    launch.add_argument("--instrument", "-i", default="EURUSD")
    launch.add_argument("--timeframe", "-t", choices=("M1", "M5", "M15", "H1"), default="M15")
    launch.add_argument(
        "--target", "-n", type=int, choices=range(1, 1001), default=32, metavar="1..1000"
    )
    launch.add_argument("--seed", "-s", type=int, default=42)
    launch.add_argument("--cycle-id")
    launch.set_defaults(handler=run)
    read = commands.add_parser("report")
    read.add_argument("report_id")
    read.add_argument("--format", "-f", choices=("html", "json"), default="html")
    read.set_defaults(handler=report)
    listing = commands.add_parser("list-reports")
    listing.add_argument("--limit", "-l", type=int, default=20)
    listing.set_defaults(handler=list_reports)
    checkpoints = commands.add_parser("checkpoint")
    checkpoints.add_argument("action", choices=("list", "show", "prune"))
    checkpoints.add_argument("--keep", type=int, default=50)
    checkpoints.set_defaults(handler=checkpoint)
    for command in (launch, read, listing, checkpoints):
        command.add_argument("--work-dir", "-w", type=Path, default=Path(".night_backtester"))
    args = vars(parser.parse_args())
    handler = args.pop("handler")
    args.pop("command")
    handler(**args)


if __name__ == "__main__":
    main()
