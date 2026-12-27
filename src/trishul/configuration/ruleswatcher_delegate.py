"""Offline RulesWatcher source registration with durable original correlation."""

import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic_ns
from typing import Literal
from uuid import uuid4

from trishul.contracts.module_configuration import (
    ModuleApproval,
    ModuleIntent,
    ModuleVersion,
    RulesWatcherScope,
    RulesWatcherSourcePayload,
)
from trishul.contracts.rule_evidence import ActorScope, Interval, record_digest
from trishul.contracts.ruleswatcher import Destination, Scope, Source, WatchReview
from trishul.ports.clock import Clock
from trishul.ruleswatcher.store import WatchStore, review_payload

from .module_store import ModuleConflict, ModuleStore

_SCOPE = RulesWatcherScope(schema_version=1, policy_scope="6" * 64, source_id="dm6-fixture-rules")
_HOST = "dm6-fixture.invalid"
_PATH = "/rules"
_TTL = timedelta(minutes=15)


class FixtureClock:
    def now_utc(self) -> datetime:
        return datetime.now(UTC)

    def monotonic_ns(self) -> int:
        return monotonic_ns()


def _source(proposer: str, prior: Source | None, freshness: int) -> Source:
    return Source(
        schema_version=1,
        source_id=_SCOPE.source_id,
        revision=prior.revision + 1 if prior else 1,
        predecessor=record_digest(prior) if prior else None,
        scope=Scope(
            schema_version=1,
            issuer="Synthetic DM-6",
            policy_scope=_SCOPE.policy_scope,
            locale="en",
            rights_id="fixture-only",
        ),
        url=f"https://{_HOST}{_PATH}",
        format="text",
        destinations=(
            Destination(
                schema_version=1,
                host=_HOST,
                path=_PATH,
                allow_descendants=False,
                query_keys=(),
            ),
        ),
        role="program",
        effective=Interval(schema_version=1, start=datetime(2000, 1, 1, tzinfo=UTC), end=None),
        rights="synthetic_bytes",
        priority="daily",
        enabled=False,
        fresh_seconds=freshness,
        authored_by=proposer,
    )


class RulesWatcherModules:
    """Own one canonical synthetic source resource within a disposable workspace."""

    def __init__(
        self, root: Path, epoch: Callable[[str, str], int | None], clock: Clock | None = None
    ) -> None:
        self.clock = clock if clock is not None else FixtureClock()
        self._epoch = epoch
        self._store = ModuleStore(root / "configuration.db")
        self._watch_path = root / "dm6-ruleswatcher.db"
        self._watch = WatchStore(self._watch_path, self.clock)
        self._watch.initialize()
        self._watch.enable_watcher()
        self._key = _SCOPE.key

    def _actor(self, name: str, scope: str) -> int:
        epoch = self._epoch(name, scope)
        if epoch is None:
            raise ModuleConflict("Authority withdrawn")
        return epoch

    def _selected(self, db: sqlite3.Connection, version: int, digest: str) -> ModuleVersion:
        record = self._store.version(db, self._key, version)
        if record.digest != digest:
            raise ModuleConflict("Payload digest changed")
        return record

    def propose(self, actor: str, expected: int, freshness: int) -> ModuleVersion:
        with self._store.transaction(write=True) as db:
            epoch = self._actor(actor, "source:propose")
            self._store.require_unheld(db, self._key)
            desired, applied = self._store.heads(db, self._key)
            if desired != expected or desired == 2**63 - 1:
                raise ModuleConflict("Desired version changed")
            prior = self._store.version(db, self._key, applied).payload.source if applied else None
            version = ModuleVersion(
                schema_version=1,
                scope=_SCOPE,
                version=desired + 1,
                proposer_epoch=epoch,
                payload=RulesWatcherSourcePayload(
                    schema_version=1,
                    source=_source(actor, prior, freshness),
                ),
                created_at=self.clock.now_utc(),
            )
            self._store.insert_version(db, version)
            return version

    def approve(
        self, actor: str, version: int, digest: str, decision: Literal["approve", "reject"]
    ) -> ModuleApproval:
        with self._store.transaction(write=True) as db:
            epoch = self._actor(actor, "source:review")
            self._store.require_unheld(db, self._key)
            record = self._selected(db, version, digest)
            desired, applied = self._store.heads(db, self._key)
            if (
                desired != version
                or applied == version
                or actor == record.payload.source.authored_by
            ):
                raise ModuleConflict("Reviewer separation or version precondition failed")
            previous = self._store.approval(db, self._key, version)
            if previous is not None:
                if (previous.reviewer, previous.reviewer_epoch, previous.decision) != (
                    actor,
                    epoch,
                    decision,
                ):
                    raise ModuleConflict("Version already reviewed")
                return previous
            now = self.clock.now_utc()
            approval = ModuleApproval(
                schema_version=1,
                version=version,
                digest=digest,
                scope_key=self._key,
                reviewer=actor,
                reviewer_epoch=epoch,
                decision=decision,
                issued_at=now,
                expires_at=now + _TTL,
            )
            self._store.insert_approval(db, approval)
            return approval

    def _check_approval(
        self, record: ModuleVersion, approval: ModuleApproval | None
    ) -> ModuleApproval:
        proposer = record.payload.source.authored_by
        if (
            approval is None
            or approval.decision != "approve"
            or (approval.scope_key, approval.version, approval.digest)
            != (self._key, record.version, record.digest)
            or proposer == approval.reviewer
            or not approval.issued_at <= self.clock.now_utc() < approval.expires_at
            or self._epoch(proposer, "source:propose") != record.proposer_epoch
            or self._epoch(approval.reviewer, "source:review") != approval.reviewer_epoch
        ):
            raise ModuleConflict("Missing current independent approval")
        return approval

    def _current(self) -> Source | None:
        return self._watch.current_source(_SCOPE.source_id, _SCOPE.policy_scope)

    def _claim(
        self, actor: str, version: int, digest: str
    ) -> tuple[ModuleVersion, ModuleIntent, str | None, bool]:
        with self._store.transaction(write=True) as db:
            applicant_epoch = self._actor(actor, "source:apply")
            record = self._selected(db, version, digest)
            existing = self._store.intent(db, self._key, version)
            if existing is not None:
                intent, evidence = existing
                if (intent.applicant, intent.digest) != (actor, digest):
                    raise ModuleConflict("Original receipt owner mismatch")
                return record, intent, evidence, False
            self._store.require_unheld(db, self._key)
            desired, applied = self._store.heads(db, self._key)
            if desired != version or applied == version:
                raise ModuleConflict("Desired version changed")
            approval = self._check_approval(record, self._store.approval(db, self._key, version))
            source = record.payload.source
            applied_source = (
                self._store.version(db, self._key, applied).payload.source if applied else None
            )
            if self._current() != applied_source or source != _source(
                source.authored_by, applied_source, source.fresh_seconds
            ):
                raise ModuleConflict("Owning source state or allowlist changed")
            review = WatchReview(
                schema_version=1,
                operation=uuid4().hex,
                subject=record_digest(source),
                scope=_SCOPE.policy_scope,
                proposer=source.authored_by,
                reviewer=approval.reviewer,
                request_digest="0" * 64,
                predecessor=source.predecessor,
                action="register",
                rollback_target=None,
                issued_at=approval.issued_at,
                expires_at=approval.expires_at,
            )
            review = review.model_copy(update={"request_digest": review_payload(review)})
            intent = ModuleIntent(
                schema_version=1,
                version=version,
                digest=digest,
                scope_key=self._key,
                applicant=actor,
                applicant_epoch=applicant_epoch,
                review=review,
            )
            self._store.insert_intent(db, intent)
            return record, intent, None, True

    def _dispatch(self, record: ModuleVersion, intent: ModuleIntent) -> None:
        with self._store.transaction() as db:
            if self._actor(intent.applicant, "source:apply") != intent.applicant_epoch:
                raise ModuleConflict("Application authority changed")
            self._check_approval(record, self._store.approval(db, self._key, record.version))
        actors = (
            ActorScope(
                schema_version=1,
                actor=intent.review.proposer,
                role="proposer",
                scopes=(_SCOPE.policy_scope,),
                synthetic_only=True,
            ),
            ActorScope(
                schema_version=1,
                actor=intent.review.reviewer,
                role="reviewer",
                scopes=(_SCOPE.policy_scope,),
                synthetic_only=True,
            ),
        )
        WatchStore(self._watch_path, self.clock, actors).register(
            record.payload.source, intent.review
        )

    @staticmethod
    def _receipt(intent: ModuleIntent, evidence: str | None) -> dict[str, object]:
        return {
            "operation": intent.review.operation,
            "version": intent.version,
            "digest": intent.digest,
            "status": "applied" if evidence else "outcome_unknown",
            "evidence": evidence,
        }

    def apply(self, actor: str, version: int, digest: str) -> dict[str, object]:
        record, intent, evidence, dispatch = self._claim(actor, version, digest)
        if not dispatch:
            return self._receipt(intent, evidence)
        try:
            self._dispatch(record, intent)
            return self._complete(record, intent)
        except ValueError, sqlite3.Error, OSError:
            return self._receipt(intent, None)

    def _complete(self, record: ModuleVersion, intent: ModuleIntent) -> dict[str, object]:
        with self._store.transaction(write=True) as db:
            current = self._store.intent(db, self._key, record.version)
            if current is None or current[0] != intent or intent.digest != record.digest:
                raise ModuleConflict("Original intent changed")
            if current[1] is not None:
                return self._receipt(intent, current[1])
            source = record.payload.source
            evidence = self._watch.registration_result(source, intent.review)
            if evidence is None or self._current() != source:
                return self._receipt(intent, None)
            self._store.complete(db, intent, evidence)
            return self._receipt(intent, evidence)

    def recover(self, actor: str, version: int, digest: str, operation: str) -> dict[str, object]:
        self._actor(actor, "source:apply")
        self._actor(actor, "source:recover")
        with self._store.transaction() as db:
            record = self._selected(db, version, digest)
            item = self._store.intent(db, self._key, version)
            if item is None or (item[0].applicant, item[0].review.operation) != (actor, operation):
                raise ModuleConflict("Original receipt owner or operation mismatch")
        try:
            return self._complete(record, item[0])
        except ValueError, sqlite3.Error, OSError:
            return self._receipt(item[0], None)

    def projection(self, actor: str, version: int | None = None) -> dict[str, object]:
        self._actor(actor, "source:read")
        with self._store.transaction() as db:
            desired, applied = self._store.heads(db, self._key)
            selected = desired if version is None else version
            record = self._store.version(db, self._key, selected) if selected else None
            approved = self._store.approval(db, self._key, selected)
            receipt = self._store.intent(db, self._key, selected)
            pending = self._store.intent(db, self._key, desired)
            applied_record = self._store.version(db, self._key, applied) if applied else None
            applied_receipt = self._store.intent(db, self._key, applied)
            try:
                current = self._current()
                verified = (
                    applied_record is not None
                    and current == applied_record.payload.source
                    and applied_receipt is not None
                    and applied_receipt[1] is not None
                    and applied_receipt[1]
                    == self._watch.registration_result(
                        applied_record.payload.source, applied_receipt[0].review
                    )
                )
                registry = (
                    "verified" if verified else ("unavailable" if applied or current else "empty")
                )
                source_revision = current.revision if current and verified else None
            except ValueError, sqlite3.Error, OSError:
                registry, source_revision = "unavailable", None
            return {
                "scope": self._key,
                "desired": desired,
                "applied": applied,
                "version": selected,
                "digest": record.digest if record else None,
                "fresh_seconds": record.payload.source.fresh_seconds if record else None,
                "created_at": record.created_at.isoformat() if record else None,
                "review": approved.decision if approved else None,
                "reviewed_at": approved.issued_at.isoformat() if approved else None,
                "review_expires_at": approved.expires_at.isoformat() if approved else None,
                "held": bool(pending and pending[1] is None),
                "enabled": False,
                "registry": registry,
                "source_revision": source_revision,
                "receipt": self._receipt(*receipt)
                if receipt and receipt[0].applicant == actor
                else None,
            }
