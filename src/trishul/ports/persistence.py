"""Future persistence semantics without a storage implementation."""

from typing import Literal, Protocol

from ..contracts.events import EventEnvelope, EventKey, ReservationCommit

AppendResult = Literal["appended", "duplicate", "conflict", "unknown"]
CommitResult = Literal["committed", "replayed", "conflict", "denied", "unknown"]


class EventStore(Protocol):
    def read_event(self, key: EventKey, /) -> EventEnvelope | None:
        """Read an immutable record by environment, producer and event identity."""
        ...

    def append_event(self, entry: EventEnvelope, /) -> AppendResult:
        """Compare and append atomically by identity.

        Same content gives duplicate; changed content gives conflict. An execution
        event also carries broker event scope when supplied. Its normalization and
        cross-producer index are storage and adapter acceptance requirements.
        Unknown outcomes require reconciliation before retry.
        """
        ...


class ReservationStore(Protocol):
    def commit_reservation(self, request: ReservationCommit, /) -> CommitResult:
        """Reserve account and portfolio capacity and persist intent and outbox together.

        Within one transaction check authoritative budget revisions, constraints,
        freshness and the current fence. Reject different content under the same
        scoped intent key. Replay a matching prior commit without more exposure.
        An unknown result cannot authorize dispatch or blind retry.
        """
        ...
