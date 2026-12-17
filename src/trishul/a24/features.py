"""Single-owner V11 feature cache and bounded synthetic event replay."""

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from threading import get_ident

from research_factory import Bar
from shared_features import FeatureSpec, SharedFeatureFactory

from ..contracts.types import utc_datetime
from .brahma import BarEvent, Brahma


@dataclass(frozen=True, slots=True)
class FeatureValue:
    instrument: str
    timeframe: str
    spec: FeatureSpec
    sequence: int
    value: Decimal | None


def _event_digest(instrument: str, timeframe: str, sequence: int, payload: str) -> str:
    document = json.dumps([instrument, timeframe, sequence, payload], separators=(",", ":"))
    return sha256(document.encode()).hexdigest()


class FeatureCoordinator:
    """One live owner; readers receive immutable values and never execute callbacks."""

    def __init__(
        self,
        path: Path,
        subscriptions: tuple[tuple[str, str, FeatureSpec], ...],
        *,
        max_events: int = 50000,
    ):
        if not 1 <= len(subscriptions) <= 1024 or len(set(subscriptions)) != len(subscriptions):
            raise ValueError("bounded unique feature subscriptions required")
        if not 1 <= max_events <= 100000:
            raise ValueError("bounded event journal required")
        self._owner = get_ident()
        self._path = path
        self._subscriptions = subscriptions
        self._max_events = max_events
        self._feed = Brahma()
        self._factory = SharedFeatureFactory(max_streams=len(subscriptions))
        self._failed = False
        self._published: dict[
            tuple[str, str], tuple[datetime, datetime, tuple[FeatureValue, ...]]
        ] = {}
        for instrument, timeframe, spec in subscriptions:
            self._factory.register(instrument, timeframe, spec)
        with sqlite3.connect(path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS feature_events (
                id INTEGER PRIMARY KEY, instrument TEXT NOT NULL, timeframe TEXT NOT NULL,
                sequence INTEGER NOT NULL, payload TEXT NOT NULL, digest TEXT NOT NULL,
                UNIQUE(instrument,timeframe,sequence)) STRICT""")
            rows = db.execute(
                "SELECT instrument,timeframe,sequence,payload,digest FROM feature_events ORDER BY id LIMIT ?",
                (max_events + 1,),
            ).fetchall()
        if len(rows) > max_events:
            raise ValueError("event journal exceeds recovery bound")
        self.recovered_events = len(rows)
        for instrument, timeframe, sequence, payload, digest in rows:
            if _event_digest(instrument, timeframe, sequence, payload) != digest:
                raise ValueError("event journal integrity failure")
            event = BarEvent(instrument, timeframe, sequence, Bar.model_validate_json(payload))
            self._apply(event, at=event.bar.available_at)
            self._publish(event)

    def _check_owner(self) -> None:
        if get_ident() != self._owner:
            raise RuntimeError("feature updates require the owning live worker")
        if self._failed:
            raise RuntimeError("feature recovery required")

    def _apply(self, event: BarEvent, *, at: datetime) -> None:
        if self._feed.ingest(event, at=at):
            self._factory.update(event.instrument, event.timeframe, event.bar)

    def _publish(self, event: BarEvent) -> None:
        values = tuple(
            FeatureValue(i, t, spec, event.sequence, self._factory.value(i, t, spec))
            for i, t, spec in self._subscriptions
            if (i, t) == (event.instrument, event.timeframe)
        )
        self._published[(event.instrument, event.timeframe)] = (
            event.bar.event_at,
            event.bar.available_at,
            values,
        )

    def read_cached(
        self, instrument: str, timeframe: str, *, at: datetime
    ) -> tuple[FeatureValue, ...] | None:
        """Return an immutable snapshot without taking a lock or running a callback."""
        at = utc_datetime(at)
        row = self._published.get((instrument, timeframe))
        if (
            self._failed
            or row is None
            or not row[0] <= at < row[0] + timedelta(minutes=2)
            or not row[1] <= at < row[1] + timedelta(minutes=2)
        ):
            return None
        return row[2]

    def ingest(self, event: BarEvent, *, at: datetime) -> tuple[FeatureValue, ...]:
        self._check_owner()
        if (event.instrument, event.timeframe) not in {(i, t) for i, t, _ in self._subscriptions}:
            raise ValueError("unsubscribed scope")
        payload = event.bar.model_dump_json()
        digest = _event_digest(event.instrument, event.timeframe, event.sequence, payload)
        try:
            with sqlite3.connect(self._path) as db:
                db.execute("BEGIN IMMEDIATE")
                prior = db.execute(
                    "SELECT payload,digest FROM feature_events WHERE instrument=? AND timeframe=? AND sequence=?",
                    (event.instrument, event.timeframe, event.sequence),
                ).fetchone()
                if prior is not None:
                    if prior != (payload, digest):
                        raise ValueError("conflicting source sequence")
                    current = self._feed.current(event.instrument, event.timeframe, at=at)
                    if current != event:
                        raise ValueError("old source replay")
                    return self.snapshot(event.instrument, event.timeframe, at=at)
                count = db.execute("SELECT count(*) FROM feature_events").fetchone()[0]
                if count >= self._max_events:
                    raise ValueError("event journal capacity exceeded")
                # Feed validation happens before the durable append; any error
                # after acceptance invalidates the worker until complete replay.
                self._apply(event, at=at)
                db.execute(
                    "INSERT INTO feature_events(instrument,timeframe,sequence,payload,digest) VALUES(?,?,?,?,?)",
                    (event.instrument, event.timeframe, event.sequence, payload, digest),
                )
        except sqlite3.Error, ValueError, OverflowError:
            self._failed = True
            raise
        self._publish(event)
        return self.snapshot(event.instrument, event.timeframe, at=at)

    def snapshot(
        self, instrument: str, timeframe: str, *, at: datetime
    ) -> tuple[FeatureValue, ...]:
        self._check_owner()
        event = self._feed.current(instrument, timeframe, at=at)
        if event is None:
            raise ValueError("stale or unavailable feed")
        return tuple(
            FeatureValue(i, t, spec, event.sequence, self._factory.value(i, t, spec))
            for i, t, spec in self._subscriptions
            if (i, t) == (instrument, timeframe)
        )
