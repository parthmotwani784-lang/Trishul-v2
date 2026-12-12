"""Preserve the complete accepted research CSV as unapproved observations."""

from csv import DictReader
from hashlib import sha256
from io import StringIO

from ..contracts.rule_evidence import ResearchCell, ResearchObservation

COLUMNS = (
    "rule_id",
    "program_id",
    "firm",
    "market",
    "program",
    "phase",
    "account_size_scope",
    "currency_scope",
    "rule_family",
    "verification_status",
    "check_class",
    "source_backed_observation",
    "formula_or_threshold",
    "denominator_or_basis",
    "threshold_equality",
    "reset_time_zone_dst",
    "effective_from",
    "effective_until",
    "purchase_cohort",
    "exceptions",
    "provider_consequence",
    "required_data",
    "responsible_module_proposed",
    "source_ids",
    "source_titles",
    "source_urls",
    "access_date",
    "unresolved_evidence",
)


def research_observations(document: bytes) -> tuple[ResearchObservation, ...]:
    """Decode a local snapshot, without inferring active rule semantics."""
    reader = DictReader(StringIO(document.decode("utf-8-sig"), newline=""), strict=True)
    if tuple(reader.fieldnames or ()) != COLUMNS:
        raise ValueError("Research input does not match the reviewed CSV columns")
    digest = sha256(document).hexdigest()
    seen: set[str] = set()
    records = []
    for row in reader:
        if None in row or any(row.get(column) is None for column in COLUMNS):
            raise ValueError("Research record has missing or extra columns")
        key = row["rule_id"]
        if key in seen:
            raise ValueError("Duplicate observation identity")
        seen.add(key)
        records.append(
            ResearchObservation(
                schema_version=1,
                kind="research_observation",
                observation_id=key,
                corpus_digest=digest,
                cells=tuple(
                    ResearchCell(schema_version=1, column=column, value=row[column])
                    for column in COLUMNS
                ),
                approved=False,
            )
        )
    return tuple(records)
