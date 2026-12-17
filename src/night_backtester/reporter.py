"""Morning Intelligence Report generator — HTML and JSON output."""

from __future__ import annotations

from pathlib import Path

from .contracts.research import Eligibility, MorningReport

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Night Backtester — Morning Intelligence Report</title>
    <style>
        :root {{
            --bg: #0d1117;
            --bg-secondary: #161b22;
            --fg: #e6edf3;
            --fg-muted: #8b949e;
            --accent: #58a6ff;
            --accent-green: #3fb950;
            --accent-red: #f85149;
            --accent-yellow: #d29922;
            --border: #30363d;
            --card-bg: #161b22;
            --table-header: #1f2428;
        }}
        @media (prefers-color-scheme: light) {{
            :root {{
                --bg: #ffffff;
                --bg-secondary: #f6f8fa;
                --fg: #24292f;
                --fg-muted: #656d76;
                --accent: #0969da;
                --accent-green: #2da44e;
                --accent-red: #cf222e;
                --accent-yellow: #9a6700;
                --border: #d0d7de;
                --card-bg: #ffffff;
                --table-header: #f6f8fa;
            }}
        }}
        * {{ box-sizing: border-box; }}
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif; background: var(--bg); color: var(--fg); margin: 0; padding: 24px; line-height: 1.5; }}
        .container {{ max-width: 1400px; margin: 0 auto; }}
        header {{ margin-bottom: 32px; }}
        h1 {{ font-size: 28px; font-weight: 600; margin: 0 0 8px; }}
        .meta {{ color: var(--fg-muted); font-size: 14px; }}
        .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 16px; margin-bottom: 32px; }}
        .card {{ background: var(--card-bg); border: 1px solid var(--border); border-radius: 8px; padding: 20px; }}
        .card h3 {{ font-size: 13px; font-weight: 600; text-transform: uppercase; color: var(--fg-muted); margin: 0 0 12px; letter-spacing: 0.5px; }}
        .stat {{ font-size: 32px; font-weight: 600; margin: 0; }}
        .stat.green {{ color: var(--accent-green); }}
        .stat.red {{ color: var(--accent-red); }}
        .stat.yellow {{ color: var(--accent-yellow); }}
        .stat.blue {{ color: var(--accent); }}
        .section {{ background: var(--card-bg); border: 1px solid var(--border); border-radius: 8px; padding: 20px; margin-bottom: 24px; }}
        .section h2 {{ font-size: 16px; font-weight: 600; margin: 0 0 16px; }}
        table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
        th, td {{ padding: 10px 12px; text-align: left; border-bottom: 1px solid var(--border); }}
        th {{ background: var(--table-header); font-weight: 600; color: var(--fg-muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; }}
        tr:hover td {{ background: var(--bg-secondary); }}
        .badge {{ display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 11px; font-weight: 600; }}
        .badge-validated {{ background: rgba(63, 185, 80, 0.15); color: var(--accent-green); }}
        .badge-screened {{ background: rgba(88, 166, 255, 0.15); color: var(--accent); }}
        .badge-rejected {{ background: rgba(248, 81, 73, 0.15); color: var(--accent-red); }}
        .badge-deferred {{ background: rgba(210, 153, 34, 0.15); color: var(--accent-yellow); }}
        .monospace {{ font-family: 'SF Mono', 'Fira Code', 'Fira Mono', Menlo, Consolas, monospace; font-size: 12px; }}
        .progress-bar {{ height: 6px; background: var(--border); border-radius: 3px; overflow: hidden; }}
        .progress-fill {{ height: 100%; background: var(--accent); border-radius: 3px; transition: width 0.3s; }}
        .footer {{ margin-top: 32px; padding-top: 24px; border-top: 1px solid var(--border); color: var(--fg-muted); font-size: 13px; }}
        .empty-state {{ text-align: center; padding: 40px; color: var(--fg-muted); }}
    </style>
</head>
<body>
    <div class="container">
        <header>
            <h1>Night Backtester — Morning Intelligence Report</h1>
            <div class="meta">
                Cycle: <span class="monospace">{cycle_id}</span> |
                Generated: {generated_at} |
                Period: {period_start} → {period_end}
            </div>
        </header>

        <div class="grid">
            <div class="card">
                <h3>Candidates Generated</h3>
                <p class="stat blue">{candidates_generated}</p>
            </div>
            <div class="card">
                <h3>Duplicates Avoided</h3>
                <p class="stat yellow">{duplicates_avoided}</p>
            </div>
            <div class="card">
                <h3>Tested</h3>
                <p class="stat">{candidates_tested}</p>
            </div>
            <div class="card">
                <h3>Validated</h3>
                <p class="stat green">{validated}</p>
            </div>
            <div class="card">
                <h3>Rejected</h3>
                <p class="stat red">{rejected}</p>
            </div>
            <div class="card">
                <h3>Total Compute</h3>
                <p class="stat">{total_compute_seconds:.1f}s</p>
            </div>
        </div>

        <div class="section">
            <h2>Funnel Progression</h2>
            <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px;">
                {funnel_cards}
            </div>
        </div>

        {best_candidates_section}

        <div class="section">
            <h2>All Outcomes</h2>
            {outcomes_table}
        </div>

        <div class="section">
            <h2>Rejection Summary</h2>
            {rejection_table}
        </div>

        <div class="section">
            <h2>Stage Performance</h2>
            {stage_table}
        </div>

        <div class="footer">
            <p>Night Backtester — Autonomous Quantitative Research Unit</p>
            <p>Provider: {compute_provider} | Next cycle suggested: {next_cycle_suggested}</p>
            <p class="monospace">Report ID: {report_id}</p>
        </div>
    </div>
</body>
</html>"""


class MorningReporter:
    """Generates morning intelligence reports in HTML and JSON formats."""

    def __init__(self, output_dir: Path):
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def generate(self, report: MorningReport) -> tuple[Path, Path]:
        """Generate both HTML and JSON reports."""
        json_path = self.output_dir / f"{report.report_id}.json"
        html_path = self.output_dir / f"{report.report_id}.html"

        # Write JSON
        json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

        # Write HTML
        html = self._render_html(report)
        html_path.write_text(html, encoding="utf-8")

        return json_path, html_path

    def _render_html(self, report: MorningReport) -> str:
        """Render HTML from template."""

        # Funnel cards
        funnel_data = [
            ("Generation", report.candidates_generated, "blue"),
            ("Deduplication", report.candidates_generated - report.duplicates_avoided, "yellow"),
            ("Feature Computation", report.candidates_tested, "blue"),
            (
                "Screening",
                sum(
                    1
                    for o in report.all_outcomes
                    if o.status in {Eligibility.SCREENED, Eligibility.VALIDATED}
                ),
                "blue",
            ),
            (
                "Backtesting",
                sum(1 for o in report.all_outcomes if o.backtest_metrics is not None),
                "blue",
            ),
            ("Validation", report.validated, "green"),
        ]
        funnel_cards = ""
        for label, count, color in funnel_data:
            funnel_cards += f"""
                <div class="card">
                    <h3>{label}</h3>
                    <p class="stat {color}">{count}</p>
                </div>"""

        # Best candidates section
        if report.best_candidates:
            best_rows = ""
            for i, outcome in enumerate(report.best_candidates, 1):
                sharpe = "N/A"
                dd = "N/A"
                if outcome.backtest_metrics and outcome.backtest_metrics.sharpe is not None:
                    sharpe = f"{float(outcome.backtest_metrics.sharpe):.2f}"
                if outcome.backtest_metrics:
                    dd = f"{float(outcome.backtest_metrics.max_equity_drawdown):.2f}"

                best_rows += f"""
                <tr>
                    <td>{i}</td>
                    <td class="monospace">{(outcome.strategy.fingerprint[:12] if outcome.strategy else "—")}...</td>
                    <td>{(outcome.strategy.instrument if outcome.strategy else "—")}</td>
                    <td>{(outcome.strategy.timeframe if outcome.strategy else "—")}</td>
                    <td>{sharpe}</td>
                    <td>{dd}</td>
                    <td><span class="badge badge-{outcome.status.value.lower()}">{outcome.status.value}</span></td>
                </tr>"""

            best_candidates_section = f"""
            <div class="section">
                <h2>Top Research Candidates</h2>
                <table>
                    <thead>
                        <tr>
                            <th>Rank</th>
                            <th>Fingerprint</th>
                            <th>Instrument</th>
                            <th>Timeframe</th>
                            <th>Sharpe</th>
                            <th>Max DD</th>
                            <th>Status</th>
                        </tr>
                    </thead>
                    <tbody>
                        {best_rows}
                    </tbody>
                </table>
            </div>"""
        else:
            best_candidates_section = """
            <div class="section">
                <h2>Top Research Candidates</h2>
                <div class="empty-state">No validated candidates this cycle.</div>
            </div>"""

        # All outcomes table
        outcome_rows = ""
        for outcome in report.all_outcomes:
            sharpe = "N/A"
            dd = "N/A"
            net = "N/A"
            if outcome.backtest_metrics and outcome.backtest_metrics.sharpe is not None:
                sharpe = f"{float(outcome.backtest_metrics.sharpe):.2f}"
            if outcome.backtest_metrics:
                dd = f"{float(outcome.backtest_metrics.max_equity_drawdown):.2f}"
                net = f"{float(outcome.backtest_metrics.net_profit):.2f}"

            outcome_rows += f"""
            <tr>
                <td class="monospace">{outcome.job_id[:20]}...</td>
                <td class="monospace">{(outcome.strategy.fingerprint[:12] if outcome.strategy else "—")}...</td>
                <td>{(outcome.strategy.instrument if outcome.strategy else "—")}</td>
                <td>{(outcome.strategy.timeframe if outcome.strategy else "—")}</td>
                <td>{net}</td>
                <td>{dd}</td>
                <td>{sharpe}</td>
                <td><span class="badge badge-{outcome.status.value.lower()}">{outcome.status.value}</span></td>
            </tr>"""

        outcomes_table = f"""
        <table>
            <thead>
                <tr>
                    <th>Job ID</th>
                    <th>Fingerprint</th>
                    <th>Instrument</th>
                    <th>Timeframe</th>
                    <th>Net Profit</th>
                    <th>Max DD</th>
                    <th>Sharpe</th>
                    <th>Status</th>
                </tr>
            </thead>
            <tbody>
                {outcome_rows}
            </tbody>
        </table>"""

        # Rejection summary table
        rejection_rows = ""
        for reason, count in sorted(report.rejection_summary.items(), key=lambda x: -x[1]):
            rejection_rows += f"""
            <tr>
                <td class="monospace">{reason}</td>
                <td>{count}</td>
            </tr>"""

        rejection_table = f"""
        <table>
            <thead>
                <tr>
                    <th>Reason</th>
                    <th>Count</th>
                </tr>
            </thead>
            <tbody>
                {rejection_rows}
            </tbody>
        </table>"""

        # Stage performance table
        stage_rows = ""
        for stage, duration in report.stage_durations.items():
            stage_rows += f"""
            <tr>
                <td>{stage}</td>
                <td>{duration:.2f}s</td>
            </tr>"""

        stage_table = f"""
        <table>
            <thead>
                <tr>
                    <th>Stage</th>
                    <th>Duration</th>
                </tr>
            </thead>
            <tbody>
                {stage_rows}
            </tbody>
        </table>"""

        return HTML_TEMPLATE.format(
            cycle_id=report.report_id,
            generated_at=report.generated_at.strftime("%Y-%m-%d %H:%M:%S UTC"),
            period_start=report.period_start.strftime("%Y-%m-%d %H:%M:%S UTC"),
            period_end=report.period_end.strftime("%Y-%m-%d %H:%M:%S UTC"),
            candidates_generated=report.candidates_generated,
            candidates_tested=report.candidates_tested,
            duplicates_avoided=report.duplicates_avoided,
            validated=report.validated,
            rejected=len(report.all_outcomes) - report.validated,
            total_compute_seconds=report.total_compute_seconds,
            funnel_cards=funnel_cards,
            best_candidates_section=best_candidates_section,
            outcomes_table=outcomes_table,
            rejection_table=rejection_table,
            stage_table=stage_table,
            compute_provider=report.compute_provider,
            next_cycle_suggested="Yes" if report.next_cycle_suggested else "No",
            report_id=report.report_id,
        )


def render_morning_report(report: MorningReport, output_dir: Path) -> tuple[Path, Path]:
    """Convenience function to generate reports."""
    reporter = MorningReporter(output_dir)
    return reporter.generate(report)
