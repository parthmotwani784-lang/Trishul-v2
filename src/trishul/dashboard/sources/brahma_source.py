"""BRAHMA market feed read source. Read-only observer; never generates signals."""

from __future__ import annotations

from datetime import datetime

from trishul.contracts.market import InstrumentSpec, MarketEvent, Quote
from trishul.contracts.types import UtcTime

from ..models import (
    DashboardSnapshot,
    ExecutionView,
    Health,
    ModuleView,
    PerformanceView,
)

MAX_INSTRUMENTS = 200
MAX_MARKET_EVENTS = 50


class BrahmaSource:
    """BRAHMA market feed read source.

    Projects market instrument and quote evidence into a DashboardSnapshot
    fragment. Reports ``unavailable`` when no feed evidence is connected.
    Never generates trading signals.
    """

    def __init__(
        self,
        *,
        instruments: tuple[InstrumentSpec, ...] = (),
        quotes: tuple[Quote, ...] = (),
        events: tuple[MarketEvent, ...] = (),
        market_intelligence_available: bool = False,
    ) -> None:
        self._instruments = instruments[:MAX_INSTRUMENTS]
        self._quote_by_instrument: dict[str, Quote] = {}
        for quote in quotes:
            # Quote contract has no instrument_id; index sequentially.
            self._quote_by_instrument[f"quote-{len(self._quote_by_instrument)}"] = quote
        self._events = events[:MAX_MARKET_EVENTS]
        self._market_intelligence_available = market_intelligence_available

    def read_snapshot(self, at: datetime) -> DashboardSnapshot:
        from trishul.contracts.types import utc_datetime

        at = utc_datetime(at)

        if not self._instruments and not self._events:
            return DashboardSnapshot(
                generated_at=at,
                modules=(
                    ModuleView(
                        name="BRAHMA",
                        health="unavailable",
                        as_of=None,
                        detail="No market feed adapter connected",
                        provenance="unavailable",
                    ),
                ),
                execution=ExecutionView(status="unavailable", provenance="unavailable"),
                performance=PerformanceView(as_of=at, provenance="unavailable"),
            )

        # Build module views from available feed evidence
        instrument_views: list[ModuleView] = []
        for spec in self._instruments:
            freshness = spec.freshness_at(at)
            health: Health = (
                "healthy" if freshness == "fresh" else "stale" if freshness == "stale" else "unavailable"
            )
            instrument_views.append(
                ModuleView(
                    name=f"BRAHMA.{spec.instrument_id}",
                    health=health,
                    as_of=spec.observed_at,
                    detail=f"Instrument {spec.instrument_id} feed {freshness}",
                    provenance="accepted_contract",
                )
            )

        # Latest observation across all events
        latest_observation: UtcTime | None = None
        for event in self._events:
            if latest_observation is None or event.event_at > latest_observation:
                latest_observation = event.event_at

        feed_freshness = "unknown"
        if latest_observation is not None:
            # Treat events as fresh if within a bounded window
            feed_freshness = "fresh" if (at - latest_observation).total_seconds() <= 300 else "stale"

        data_gaps = sum(1 for spec in self._instruments if spec.freshness_at(at) != "fresh")

        modules: tuple[ModuleView, ...] = tuple(
            [
                ModuleView(
                    name="BRAHMA",
                    health=(
                        "healthy"
                        if feed_freshness == "fresh" and data_gaps == 0
                        else "degraded"
                        if feed_freshness == "fresh"
                        else "stale"
                    ),
                    as_of=latest_observation,
                    detail=(
                        f"{len(self._instruments)} instruments, {data_gaps} gap(s), "
                        f"feed {feed_freshness}"
                    ),
                    provenance="accepted_contract",
                ),
                *instrument_views,
            ]
        )

        return DashboardSnapshot(
            generated_at=at,
            modules=modules,
            execution=ExecutionView(status="planned", provenance="unavailable"),
            performance=PerformanceView(as_of=at, provenance="unavailable"),
        )
