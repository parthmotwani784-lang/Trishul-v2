"""Night Backtester CLI — autonomous research cycle execution."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import typer

from .orchestrator import create_orchestrator
from .reporter import render_morning_report
from .contracts.research import ResearchDataset, ResearchBar, SessionGap

app = typer.Typer(
    name="night-backtester",
    help="TRISHUL V2 Night Backtester — Autonomous Quantitative Research",
    no_args_is_help=True,
)


@app.command()
def run(
    instrument: str = typer.Option("EURUSD", "--instrument", "-i", help="Trading instrument"),
    timeframe: str = typer.Option("M15", "--timeframe", "-t", help="Timeframe (M1, M5, M15, H1)"),
    target: int = typer.Option(1000, "--target", "-n", help="Target candidates per cycle"),
    seed: int = typer.Option(42, "--seed", "-s", help="RNG seed for determinism"),
    work_dir: Path = typer.Option(Path.cwd() / ".night_backtester", "--work-dir", "-w", help="Working directory"),
    use_mock_kaggle: bool = typer.Option(False, "--mock-kaggle", help="Use mock Kaggle provider"),
    use_v11_engine: bool = typer.Option(False, "--v11-engine", help="Use V11 frozen research engine"),
    cycle_id: str | None = typer.Option(None, "--cycle-id", help="Custom cycle ID"),
):
    """Run a full autonomous research cycle."""
    # Create synthetic dataset for testing
    bars = _generate_synthetic_bars(instrument, timeframe, 500, seed)
    manifest_hash = _compute_manifest_hash(bars, instrument, timeframe, seed)
    dataset = ResearchDataset(
        version=f"synthetic_{instrument}_{timeframe}_{datetime.now(timezone.utc).strftime('%Y%m%d')}",
        instrument=instrument,
        timeframe=timeframe,
        partition="research",
        start=bars[0].event_at,
        end=bars[-1].event_at,
        availability_cutoff=bars[-1].available_at,
        lineage="synthetic",
        manifest_hash=manifest_hash,
        bars=bars,
        session_gaps=(),
        decision_start=50,
    )

    typer.echo(f"Starting research cycle: {cycle_id or 'auto'}")
    typer.echo(f"Dataset: {dataset.version} ({len(bars)} bars)")
    typer.echo(f"Target candidates: {target}")
    typer.echo(f"Work directory: {work_dir}")
    typer.echo(f"Engine: {'V11 frozen' if use_v11_engine else 'mock'}")

    orchestrator = create_orchestrator(
        dataset=dataset,
        cycle_id=cycle_id,
        target_candidates=target,
        use_mock_engines=not use_v11_engine,
        use_v11_engine=use_v11_engine,
        use_mock_kaggle=use_mock_kaggle,
        rng_seed=seed,
        work_dir=work_dir,
    )

    try:
        report = orchestrator.run_cycle()
        json_path, html_path = render_morning_report(report, work_dir / "reports")

        typer.echo("\n✓ Research cycle completed")
        typer.echo(f"  Validated: {report.validated}")
        typer.echo(f"  Tested: {report.candidates_tested}")
        typer.echo(f"  Compute: {report.total_compute_seconds:.1f}s")
        typer.echo(f"  Report: {html_path}")
    except Exception as e:
        typer.echo(f"\n✗ Research cycle failed: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def report(
    report_id: str = typer.Argument(..., help="Report ID to view"),
    work_dir: Path = typer.Option(Path.cwd() / ".night_backtester", "--work-dir", "-w", help="Working directory"),
    format: str = typer.Option("html", "--format", "-f", help="Output format (html, json)"),
):
    """View a previously generated morning report."""
    report_path = work_dir / "reports" / f"{report_id}.{format}"
    if not report_path.exists():
        typer.echo(f"Report not found: {report_path}", err=True)
        raise typer.Exit(1)

    if format == "json":
        typer.echo(report_path.read_text())
    else:
        typer.echo(f"Open in browser: file://{report_path.absolute()}")


@app.command()
def list_reports(
    work_dir: Path = typer.Option(Path.cwd() / ".night_backtester", "--work-dir", "-w", help="Working directory"),
    limit: int = typer.Option(20, "--limit", "-l", help="Max reports to list"),
):
    """List available morning reports."""
    reports_dir = work_dir / "reports"
    if not reports_dir.exists():
        typer.echo("No reports directory found")
        return

    reports = sorted(reports_dir.glob("*.html"), reverse=True)[:limit]
    if not reports:
        typer.echo("No reports found")
        return

    for r in reports:
        typer.echo(r.stem)


@app.command()
def checkpoint(
    action: str = typer.Argument(..., help="Action: list, show, prune"),
    work_dir: Path = typer.Option(Path.cwd() / ".night_backtester", "--work-dir", "-w", help="Working directory"),
    keep: int = typer.Option(50, "--keep", help="Checkpoints to keep (prune action)"),
):
    """Manage pipeline checkpoints."""
    from .ports.persistence_impl import SQLiteCheckpointStore

    cp_store = SQLiteCheckpointStore(work_dir / "checkpoints" / "pipeline.sqlite")

    if action == "list":
        checkpoints = cp_store.list_checkpoints(limit=20)
        for cp in checkpoints:
            typer.echo(f"{cp.checkpoint_hash[:16]} | {cp.timestamp} | {cp.phase} | jobs: {cp.completed_count}")
    elif action == "prune":
        removed = cp_store.prune_old(keep_latest=keep)
        typer.echo(f"Pruned {removed} old checkpoints")
    elif action == "show":
        latest = cp_store.load_latest()
        if latest:
            typer.echo(latest.model_dump_json(indent=2))
        else:
            typer.echo("No checkpoints found")
    else:
        typer.echo(f"Unknown action: {action}", err=True)
        raise typer.Exit(1)

    cp_store.close()


def _generate_synthetic_bars(instrument: str, timeframe: str, count: int, seed: int) -> list[ResearchBar]:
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

        spread = Decimal("0.0001")
        high = base_price + Decimal(str(rng.uniform(0, 0.0005)))
        low = base_price - Decimal(str(rng.uniform(0, 0.0005)))
        open_ = base_price + Decimal(str(rng.uniform(-0.0003, 0.0003)))
        close = base_price + Decimal(str(rng.uniform(-0.0003, 0.0003)))

        # Clamp
        high = max(high, open_, close)
        low = min(low, open_, close)

        from datetime import timedelta
        event_at = datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=i * 15)
        available_at = event_at + timedelta(seconds=1)

        bars.append(ResearchBar(
            event_at=event_at,
            available_at=available_at,
            open=open_,
            high=high,
            low=low,
            close=close,
            timeframe=timeframe,
            volume=Decimal(str(rng.randint(100, 10000))),
            volume_kind="tick",
        ))

    return bars


def _compute_manifest_hash(bars: list[ResearchBar], instrument: str, timeframe: str, seed: int) -> str:
    """Compute SHA-256 manifest hash for dataset."""
    import hashlib
    # Create deterministic hash from bars content
    content = f"{instrument}:{timeframe}:{seed}:{len(bars)}:"
    for b in bars:
        content += f"{b.event_at.isoformat()}:{b.open}:{b.high}:{b.low}:{b.close}:{b.volume}:"
    return hashlib.sha256(content.encode()).hexdigest()


def main():
    app()


if __name__ == "__main__":
    main()