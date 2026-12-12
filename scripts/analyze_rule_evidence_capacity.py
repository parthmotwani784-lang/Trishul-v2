"""Calculate offline RulesWatcher demand from the accepted source register."""

import csv
import json
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from urllib.parse import urldefrag

INITIAL_FIRMS = frozenset(
    {
        "Apex Trader Funding",
        "FTMO",
        "FundedNext",
        "FundingPips",
        "Alpha Capital Group",
        "FXIFY",
        "The5ers",
        "E8 Markets",
        "Goat Funded Trader",
        "Blue Guardian",
        "Maven Trading",
    }
)
ROOT = Path(__file__).resolve().parents[1]


def scenarios(sources: int, issuers: int) -> list[dict[str, int | str]]:
    estimates: list[dict[str, int | str]] = []
    for active in sorted({0, min(5, sources), min(15, sources), sources}):
        fetches = sources + 3 * active
        average_requests = Decimal(fetches) + Decimal(issuers) / 7 + Decimal(sources) / 30
        batch_day = fetches + issuers + sources
        estimates.append(
            {
                "active_urls": active,
                "regular_fetches": fetches,
                "avg_with_one_retry_for_10_pct": str(
                    (average_requests * Decimal("1.10")).quantize(Decimal("0.01"))
                ),
                "coincident_discovery_and_audit": batch_day,
                "coincident_day_max_two_retries": batch_day * 3,
                "extracts_if_quarter_change": int(
                    (Decimal(fetches) / 4).to_integral_value(rounding=ROUND_CEILING)
                ),
                "extracts_if_all_change": fetches,
            }
        )
    return estimates


def main() -> None:
    source = ROOT / "docs/research/RULE_SOURCE_REGISTER.csv"
    with source.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, strict=True))
    report = {}
    for label, group in (
        ("initial", [row for row in rows if row["official_publisher"] in INITIAL_FIRMS]),
        ("expansion", rows),
    ):
        urls = {urldefrag(row["resolved_url"])[0] for row in group}
        issuers = {row["official_publisher"] for row in group}
        report[label] = {
            "entries": len(group),
            "distinct_resolved_urls": len(urls),
            "issuers": len(issuers),
            "scenarios": scenarios(len(urls), len(issuers)),
        }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
