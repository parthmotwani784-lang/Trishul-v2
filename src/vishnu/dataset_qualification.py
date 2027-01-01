"""V1 — Dataset qualification.

Qualifies small deterministic synthetic datasets: provenance and immutable
identity, coverage and integrity evidence, timestamp/symbol/feature alignment,
missing/duplicate detection, feature availability timestamps, chronological
partitions, look-ahead/leakage prevention, warm-up handling and reproducible
fingerprints.

Only synthetic datasets are used. The historical archive is never accessed.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from fractions import Fraction
from itertools import islice
from typing import cast

from validation_registry import ValidationRegistry

from research_factory import Bar, SessionGap, partitions

from .contracts import (
    MAX_ROWS,
    DatasetIdentity,
    QualificationState,
    QualifiedDataset,
)


class DatasetQualifier:
    """Qualifies and registers synthetic dataset identity without mutation."""

    def __init__(self, registry: ValidationRegistry):
        self.registry = registry

    def qualify(
        self,
        bars: Iterable[Bar],
        *,
        version: str,
        instrument: str,
        timeframe: str,
        partition: str,
        start: datetime,
        end: datetime,
        availability_cutoff: datetime,
        lineage: str,
        source_provenance: str = "synthetic",
        source_bytes: bytes | None = None,
        session_gaps: tuple[SessionGap, ...] = (),
    ) -> QualifiedDataset:
        """Run integrity and alignment checks, then bind an immutable identity.

        Returns a :class:`QualifiedDataset` whose ``state`` is
        ``QUALIFIED`` only when every integrity check passes; otherwise
        ``REJECTED`` with an explicit ``rejection_reason``.
        """
        bar_tuple = tuple(islice(bars, MAX_ROWS + 1))
        if any(t.utcoffset() != timedelta(0) for t in (start, end, availability_cutoff)):
            raise ValueError("UTC dataset boundaries required")
        if start >= end or not all((version, instrument, timeframe, lineage, source_provenance)):
            raise ValueError("complete dataset identity and ordered boundaries required")
        if partition not in {"research", "validation"}:
            raise ValueError(
                "VISHNU cannot open a sealed holdout; use the separately reviewed registry path"
            )
        if not source_provenance.startswith("synthetic"):
            raise ValueError("only declared synthetic provenance is authorized")
        if not bar_tuple:
            return QualifiedDataset(
                identity=DatasetIdentity(
                    version=version,
                    instrument=instrument,
                    timeframe=timeframe,
                    partition=partition,
                    start=start,
                    end=end,
                    availability_cutoff=availability_cutoff,
                    lineage=lineage,
                    source_provenance=source_provenance,
                    manifest_hash="",
                    row_count=0,
                ),
                state=QualificationState.REJECTED,
                rejection_reason="empty_dataset",
            )
        if len(bar_tuple) > MAX_ROWS:
            return QualifiedDataset(
                identity=DatasetIdentity(
                    version=version,
                    instrument=instrument,
                    timeframe=timeframe,
                    partition=partition,
                    start=start,
                    end=end,
                    availability_cutoff=availability_cutoff,
                    lineage=lineage,
                    source_provenance=source_provenance,
                    manifest_hash="",
                    row_count=len(bar_tuple),
                ),
                state=QualificationState.REJECTED,
                rejection_reason="row_count_exceeds_bound",
            )
        duration = {"M1": 1, "M5": 5, "M15": 15, "H1": 60}.get(timeframe)
        gaps = {(gap.previous_at, gap.next_at) for gap in session_gaps}
        if duration is None or len(gaps) != len(session_gaps) or len(gaps) > 64:
            raise ValueError("supported timeframe and bounded unique synthetic gaps required")
        interval = timedelta(minutes=duration)
        for previous, current in zip(bar_tuple, bar_tuple[1:], strict=False):
            delta = current.event_at - previous.event_at
            if delta != interval and not (
                delta > interval
                and delta % interval == timedelta(0)
                and (previous.event_at, current.event_at) in gaps
            ):
                # Repeated or out-of-order events are rejected by the checks below;
                # this also closes the increasing-availability duplicate bypass.
                if delta > timedelta(0):
                    raise ValueError("missing or mixed synthetic timeframe interval")
                if current.available_at > previous.available_at:
                    raise ValueError("duplicate or reversed event timestamp")

        # Every bar must be a valid, causal, UTC bar. Bar construction already
        # enforces OHLC, UTC, available_at >= event_at and volume pairing.
        for bar in bar_tuple:
            Bar.model_validate(bar.model_dump())
            if bar.timeframe is not None and bar.timeframe != timeframe:
                return QualifiedDataset(
                    identity=DatasetIdentity(
                        version=version,
                        instrument=instrument,
                        timeframe=timeframe,
                        partition=partition,
                        start=start,
                        end=end,
                        availability_cutoff=availability_cutoff,
                        lineage=lineage,
                        source_provenance=source_provenance,
                        manifest_hash="",
                        row_count=len(bar_tuple),
                    ),
                    state=QualificationState.REJECTED,
                    rejection_reason="bar_timeframe_disagrees",
                )
            if not bar.event_at.utcoffset() == timedelta(0):
                return QualifiedDataset(
                    identity=DatasetIdentity(
                        version=version,
                        instrument=instrument,
                        timeframe=timeframe,
                        partition=partition,
                        start=start,
                        end=end,
                        availability_cutoff=availability_cutoff,
                        lineage=lineage,
                        source_provenance=source_provenance,
                        manifest_hash="",
                        row_count=len(bar_tuple),
                    ),
                    state=QualificationState.REJECTED,
                    rejection_reason="non_utc_timestamp",
                )

        # Strict chronological ordering and duplicate detection.
        last_key: tuple[datetime, datetime] | None = None
        for bar in bar_tuple:
            key = (bar.available_at, bar.event_at)
            if last_key is not None and key <= last_key:
                return QualifiedDataset(
                    identity=DatasetIdentity(
                        version=version,
                        instrument=instrument,
                        timeframe=timeframe,
                        partition=partition,
                        start=start,
                        end=end,
                        availability_cutoff=availability_cutoff,
                        lineage=lineage,
                        source_provenance=source_provenance,
                        manifest_hash="",
                        row_count=len(bar_tuple),
                    ),
                    state=QualificationState.REJECTED,
                    rejection_reason="duplicate_or_unordered_bar",
                )
            last_key = key

        # Coverage: every bar must fall within the declared dataset interval
        # and be available before the cutoff (causal availability).
        for bar in bar_tuple:
            if not (start <= bar.event_at < end):
                return QualifiedDataset(
                    identity=DatasetIdentity(
                        version=version,
                        instrument=instrument,
                        timeframe=timeframe,
                        partition=partition,
                        start=start,
                        end=end,
                        availability_cutoff=availability_cutoff,
                        lineage=lineage,
                        source_provenance=source_provenance,
                        manifest_hash="",
                        row_count=len(bar_tuple),
                    ),
                    state=QualificationState.REJECTED,
                    rejection_reason="bar_outside_dataset_interval",
                )
            if bar.available_at > availability_cutoff:
                return QualifiedDataset(
                    identity=DatasetIdentity(
                        version=version,
                        instrument=instrument,
                        timeframe=timeframe,
                        partition=partition,
                        start=start,
                        end=end,
                        availability_cutoff=availability_cutoff,
                        lineage=lineage,
                        source_provenance=source_provenance,
                        manifest_hash="",
                        row_count=len(bar_tuple),
                    ),
                    state=QualificationState.REJECTED,
                    rejection_reason="bar_unavailable_before_cutoff",
                )

        # Volume provenance must be paired consistently across the dataset.
        volume_kinds = {bar.volume_kind for bar in bar_tuple}
        if len(volume_kinds) > 1:
            return QualifiedDataset(
                identity=DatasetIdentity(
                    version=version,
                    instrument=instrument,
                    timeframe=timeframe,
                    partition=partition,
                    start=start,
                    end=end,
                    availability_cutoff=availability_cutoff,
                    lineage=lineage,
                    source_provenance=source_provenance,
                    manifest_hash="",
                    row_count=len(bar_tuple),
                ),
                state=QualificationState.REJECTED,
                rejection_reason="mixed_volume_provenance",
            )
        volume_kind = volume_kinds.pop() if volume_kinds else None
        if bar_tuple[0].event_at != start or bar_tuple[-1].event_at + interval != end:
            raise ValueError("incomplete declared synthetic dataset coverage")

        # Build a canonical manifest and bind it immutably in the registry.
        manifest = {
            "schema": "vishnu-dataset-v2",
            "source_provenance": source_provenance,
            "source_sha256": __import__("hashlib").sha256(source_bytes).hexdigest()
            if source_bytes is not None
            else None,
            "bars": [bar.model_dump(mode="json") for bar in bar_tuple],
            "session_gaps": [
                {
                    "previous_at": gap.previous_at.isoformat(),
                    "next_at": gap.next_at.isoformat(),
                    "reason": gap.reason,
                }
                for gap in session_gaps
            ],
            "version": version,
            "instrument": instrument,
            "timeframe": timeframe,
            "partition": partition,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "availability_cutoff": availability_cutoff.isoformat(),
            "lineage": lineage,
            "row_count": len(bar_tuple),
            "volume_kind": volume_kind,
            "first_event_at": bar_tuple[0].event_at.isoformat(),
            "last_event_at": bar_tuple[-1].event_at.isoformat(),
        }
        import hashlib
        import json

        manifest_bytes = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
        manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()

        try:
            # Always classify the actual payload, independently of dataset names,
            # optional caller bytes or the partition included in the manifest.
            source_rows = []
            for bar in bar_tuple:
                row = bar.model_dump(mode="json")
                for name in ("open", "high", "low", "close", "volume"):
                    value = getattr(bar, name)
                    row[name] = str(Fraction(value)) if value is not None else None
                row["timeframe"] = timeframe
                source_rows.append(row)
            payload_bytes = json.dumps(source_rows, sort_keys=True, separators=(",", ":")).encode()
            digest = self.registry.register_dataset(
                manifest_bytes, partition, source_bytes=payload_bytes
            )
        except (ValueError, PermissionError) as exc:
            return QualifiedDataset(
                identity=DatasetIdentity(
                    version=version,
                    instrument=instrument,
                    timeframe=timeframe,
                    partition=partition,
                    start=start,
                    end=end,
                    availability_cutoff=availability_cutoff,
                    lineage=lineage,
                    source_provenance=source_provenance,
                    manifest_hash=manifest_hash,
                    row_count=len(bar_tuple),
                    volume_kind=volume_kind,
                ),
                state=QualificationState.REJECTED,
                rejection_reason=f"registry_rejected:{exc}",
            )

        return QualifiedDataset(
            identity=DatasetIdentity(
                version=version,
                instrument=instrument,
                timeframe=timeframe,
                partition=partition,
                start=start,
                end=end,
                availability_cutoff=availability_cutoff,
                lineage=lineage,
                source_provenance=source_provenance,
                manifest_hash=manifest_hash,
                row_count=len(bar_tuple),
                volume_kind=volume_kind,
            ),
            state=QualificationState.QUALIFIED,
            evidence={
                "registry_digest": digest,
                "first_event_at": bar_tuple[0].event_at.isoformat(),
                "last_event_at": bar_tuple[-1].event_at.isoformat(),
                "session_gaps": len(session_gaps),
                "calendar_coverage": "unverified",
                "qualification_scope": "synthetic_payload_integrity_only",
            },
        )

    def chronology_parts(
        self,
        samples: Iterable[tuple[datetime, datetime]],
        train_end: datetime,
        validation_end: datetime,
        test_start: datetime,
    ) -> dict[str, list[tuple[datetime, datetime]]]:
        """Chronological train/validation/test partition with purge and embargo.

        Delegates to ``research_factory.partitions`` and enforces strict
        ``train_end < validation_end < test_start`` so no look-ahead leakage
        can cross a boundary.
        """
        return cast(
            "dict[str, list[tuple[datetime, datetime]]]",
            partitions(samples, train_end, validation_end, test_start),
        )
