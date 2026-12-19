"""Bounded completed-bar coordination with explicit sequence and freshness checks."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from research_factory import Bar

from ..contracts.firm import FirmRule
from ..contracts.types import utc_datetime


@dataclass(frozen=True, slots=True)
class BarEvent:
    instrument: str
    timeframe: str
    sequence: int
    bar: Bar


class Brahma:
    """Coordinate observations and rule evidence; never predict or authorize trades."""

    def __init__(self, *, max_scopes: int = 128, max_age: timedelta = timedelta(minutes=2)):
        if not 1 <= max_scopes <= 1024 or not timedelta(0) < max_age <= timedelta(hours=1):
            raise ValueError("bounded feed configuration required")
        self._max_scopes = max_scopes
        self._max_age = max_age
        self._last: dict[tuple[str, str], BarEvent] = {}
        self._blocked: set[tuple[str, str]] = set()
        self._rules: dict[str, FirmRule] = {}

    def ingest(self, event: BarEvent, *, at: datetime) -> bool:
        at = utc_datetime(at)
        scope = (event.instrument, event.timeframe)
        if not all(scope) or type(event.sequence) is not int or event.sequence < 1:
            raise ValueError("invalid feed scope or sequence")
        if scope not in self._last and len(self._last) >= self._max_scopes:
            raise ValueError("feed scope capacity exceeded")
        checked = Bar.model_validate(event.bar)
        if checked.timeframe is not None and checked.timeframe != event.timeframe:
            raise ValueError("timeframe mismatch")
        previous = self._last.get(scope)
        if previous is not None and event == previous:
            return False
        if scope in self._blocked:
            raise ValueError("feed scope requires reviewed recovery")
        if (
            checked.available_at > at
            or checked.event_at > at
            or at - checked.available_at >= self._max_age
            or at - checked.event_at >= self._max_age
            or previous is None
            and event.sequence != 1
            or previous is not None
            and (
                event.sequence != previous.sequence + 1
                or checked.event_at <= previous.bar.event_at
                or checked.available_at < previous.bar.available_at
            )
        ):
            self._blocked.add(scope)
            raise ValueError("stale, noncausal, or discontinuous feed")
        self._last[scope] = event
        return True

    def restore(self, event: BarEvent) -> None:
        """Seed a fresh scope with its last verified completed bar."""
        scope = (event.instrument, event.timeframe)
        if scope in self._last or event.sequence < 1:
            raise ValueError("invalid feed recovery predecessor")
        self.ingest(replace(event, sequence=1), at=event.bar.available_at)
        self._last[scope] = event

    def current(self, instrument: str, timeframe: str, *, at: datetime) -> BarEvent | None:
        at = utc_datetime(at)
        scope = (instrument, timeframe)
        event = self._last.get(scope)
        if (
            event is None
            or scope in self._blocked
            or not event.bar.available_at <= at < event.bar.available_at + self._max_age
            or not event.bar.event_at <= at < event.bar.event_at + self._max_age
        ):
            return None
        return event

    def remember_rule(self, account_alias: str, rule: FirmRule) -> None:
        if (
            not account_alias
            or len(self._rules) >= self._max_scopes
            and account_alias not in self._rules
        ):
            raise ValueError("bounded account rule scope required")
        self._rules[account_alias] = FirmRule.model_validate(rule)

    def rule(self, account_alias: str, *, at: datetime) -> FirmRule | None:
        at = utc_datetime(at)
        rule = self._rules.get(account_alias)
        if (
            rule is None
            or at < rule.effective_from
            or (rule.effective_until is not None and at >= rule.effective_until)
        ):
            return None
        return rule
