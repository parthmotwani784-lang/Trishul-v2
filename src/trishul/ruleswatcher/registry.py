"""Inert research seed ingestion from the pinned Phase 6.5A-R source register."""

import csv
from io import StringIO

from ..contracts.ruleswatcher import MAX_SEED, ResearchSeed, Source
from .transport import address, permit_url, validate_destination

LAUNCH_FIRMS = frozenset(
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


def research_sources(csv_bytes: bytes) -> tuple[ResearchSeed, ...]:
    if len(csv_bytes) > 1024 * 1024:
        raise ValueError("Research seed register too large")
    reader = csv.DictReader(StringIO(csv_bytes.decode("utf-8-sig"), newline=""), strict=True)
    ids: set[str] = set()
    seeds = []
    for row in reader:
        key = row["source_id"]
        if key in ids or len(ids) >= MAX_SEED:
            raise ValueError("Duplicate or excessive seed inventory")
        ids.add(key)
        seeds.append(
            ResearchSeed(
                schema_version=1,
                source_id=key,
                issuer=row["official_publisher"],
                source_kind=row["source_kind"],
                requested_url=row["requested_url"],
                resolved_url=row["resolved_url"],
                launch_candidate=row["official_publisher"] in LAUNCH_FIRMS,
                monitoring_enabled=False,
                verified_current=False,
            )
        )
    return tuple(seeds)


def reviewed_url(source: Source) -> str:
    for guard in source.destinations:
        validate_destination(guard)
    return permit_url(source.url, source.destinations).url


def physical_key(source: Source) -> tuple[object, ...]:
    return (
        address(source.url).url,
        source.scope,
        source.rights,
        source.format,
        frozenset(source.destinations),
    )
