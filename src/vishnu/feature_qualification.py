"""Payload-bound qualification using the exact frozen shared feature stream."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from datetime import datetime
from itertools import islice
from typing import Any

from research_factory import Bar, Dataset
from shared_features import FeatureSpec, FeatureStream

from .contracts import MAX_ROWS, FeatureIdentity, QualificationState, QualifiedFeature


class FeatureQualifier:
    def __init__(self, factory: FeatureStream | None = None):
        self.factory = factory

    def qualify(
        self,
        spec: FeatureSpec,
        dataset: Dataset,
        *,
        implementation: str = "shared_feature_factory",
        bars: Iterable[Bar] | None = None,
        warmup_bars: int = 0,
    ) -> QualifiedFeature:
        parameters = {
            "name": spec.name,
            "period": str(spec.period),
            "fast": str(spec.fast),
            "slow": str(spec.slow),
            "multiplier": str(spec.multiplier),
            "max_bars": str(spec.max_bars),
            "signal_period": str(spec.signal_period),
        }
        identity = FeatureIdentity(
            dataset.version,
            implementation,
            tuple(sorted(parameters.items())),
            0,
            dataset.lineage,
            "",
        )
        try:
            checked = FeatureSpec(
                name=spec.name,
                period=spec.period,
                fast=spec.fast,
                slow=spec.slow,
                multiplier=spec.multiplier,
                max_bars=spec.max_bars,
                signal_period=spec.signal_period,
            )
        except ValueError as exc:
            return QualifiedFeature(
                identity,
                QualificationState.REJECTED,
                rejection_reason=f"invalid_feature_spec:{exc}",
            )
        if not 0 <= warmup_bars <= MAX_ROWS or implementation != "shared_feature_factory":
            raise ValueError("bounded warmup and the actual shared feature implementation required")
        rows = tuple(islice(bars if bars is not None else (), MAX_ROWS + 1))
        if len(rows) > MAX_ROWS:
            raise ValueError("bounded synthetic feature input required")
        payload = {
            "dataset": dataset.model_dump(mode="json"),
            "parameters": parameters,
            "implementation": implementation,
            "warmup": warmup_bars,
            "bars": [bar.model_dump(mode="json") for bar in rows],
        }
        fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        available_from: datetime | None = None
        required = max(spec.period, spec.slow, warmup_bars)
        identity = FeatureIdentity(
            dataset.version,
            implementation,
            tuple(sorted(parameters.items())),
            required,
            dataset.lineage,
            fingerprint,
        )
        try:
            if any(
                not dataset.start <= b.event_at < dataset.end
                or b.available_at > dataset.availability_cutoff
                or b.timeframe not in (None, dataset.timeframe)
                for b in rows
            ):
                raise ValueError("bar outside dataset scope or availability cutoff")
            stream = FeatureStream(checked)
            previous_event = None
            for index, bar in enumerate(rows):
                Bar.model_validate(bar.model_dump())
                if previous_event is not None and bar.event_at <= previous_event:
                    raise ValueError("unique increasing completed-bar events required")
                previous_event = bar.event_at
                value = stream.update(bar)
                if value is not None and available_from is None and index >= warmup_bars:
                    available_from = bar.available_at
        except ValueError as exc:
            return QualifiedFeature(
                identity,
                QualificationState.REJECTED,
                rejection_reason=f"invalid_feature_input:{exc}",
            )
        ready = available_from is not None and len(rows) > required
        return QualifiedFeature(
            identity,
            QualificationState.QUALIFIED if ready else QualificationState.DEFERRED,
            available_from=available_from,
            warmup_bars=required,
            rejection_reason=None if ready else "insufficient_feature_warmup",
        )

    def stream_value(self, spec: FeatureSpec, bars: Iterable[Bar]) -> list[dict[str, Any]]:
        rows = tuple(islice(bars, MAX_ROWS + 1))
        if len(rows) > MAX_ROWS:
            raise ValueError("bounded synthetic feature input required")
        stream = FeatureStream(spec)
        results = []
        for bar in rows:
            value = stream.update(bar)
            results.append(
                {
                    "available_at": bar.available_at,
                    "value": value,
                    "mean": value if spec.name == "sma" else None,
                }
            )
        return results
