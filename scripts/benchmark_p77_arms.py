"""Opt-in experimental treatments for the focused synthetic benchmark."""

import sqlite3
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from time import perf_counter_ns
from typing import Any
from unittest.mock import patch

from trishul.contracts.policy_integration import PolicyAdmission
from trishul.contracts.rule_policy import MeasurementCheck
from trishul.risk_authority import policy_ledger
from trishul.risk_authority.exposure_index import generation as canonical_generation
from trishul.risk_authority.exposure_index import reconciliation_pending, stamp, versions
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.ledger import LedgerResult, _account_key
from trishul.risk_authority.policy_checks import authorize_integrated as canonical_authorize
from trishul.risk_authority.prepared_accounts import PreparedAccounts, _PreparedBatch
from trishul.risk_authority.priority_writer import PriorityGuardianWriter, QueuedOutcome

_scope: ContextVar[object | None] = ContextVar("benchmark_exposure_scope", default=None)
_ready: ContextVar[policy_ledger._ReadyAccount | None] = ContextVar("benchmark_ready", default=None)
_read_witness: ContextVar[tuple[sqlite3.Connection, str, str, tuple[int, int, int]] | None] = (
    ContextVar("benchmark_read_witness", default=None)
)
_cohort: ContextVar[tuple[tuple[tuple[str, str], ...], int] | None] = ContextVar(
    "benchmark_cohort", default=None
)


def scoped_witness(
    db: sqlite3.Connection, key: str, portfolio: str, *, needs_members: bool
) -> tuple[tuple[int, int, int], tuple[tuple[str, int], ...]]:
    own = versions(db, key, portfolio)
    if not needs_members:
        return own, ()
    members = tuple(
        (str(row[0]), int(row[1]))
        for row in db.execute(
            """SELECT a.id,COALESCE(v.value,0) FROM accounts a
               LEFT JOIN admission_versions v ON v.scope='account' AND v.key=a.id
               WHERE a.portfolio_id=? ORDER BY a.id""",
            (portfolio,),
        )
    )
    return own, members


class ScopedLedger(GuardianLedger):
    """Use the canonical builder with a scoped, time-checked cache key."""

    _benchmark_context_at: datetime | None = None
    _benchmark_expiry_misses = 0

    def _exposure_context_cached(
        self,
        db: sqlite3.Connection,
        key: str,
        enrollment: Any,
        projection: Any,
        checkpoint: Any,
        budget: Any,
        at: datetime,
        evidence: Any,
    ) -> tuple[Any, str]:
        portfolio = budget.portfolio_id
        # Check the same constituent scope and half-open publication windows
        # before asking the canonical builder to reuse an immutable context.
        invalid = db.execute(
            """SELECT CASE WHEN e.state='ready' AND e.expires<=? THEN 1 ELSE 0 END AS expired
               FROM accounts a LEFT JOIN verified_exposure e
                 ON e.account=a.id AND e.portfolio=a.portfolio_id
               WHERE a.portfolio_id=? AND
                 (e.account IS NULL OR e.state<>'ready' OR e.as_of<>? OR e.currency<>?
                  OR e.starts>? OR e.expires<=?) ORDER BY expired DESC LIMIT 1""",
            (
                stamp(at),
                portfolio,
                stamp(checkpoint.latest.observation.event_at),
                budget.currency,
                stamp(at),
                stamp(at),
            ),
        ).fetchone()
        if invalid is not None:
            if invalid[0]:
                with self._exposure_context_cache_lock:
                    self._benchmark_expiry_misses += 1
            return (
                None,
                "reconciliation_pending"
                if reconciliation_pending(db, portfolio, at)
                else "exposure_unreconciled",
            )
        needs_members = any(
            isinstance(rule.claim.check, MeasurementCheck)
            and rule.claim.check.topic == "portfolio_risk"
            for rule in (*projection.policy.provider, *projection.policy.internal)
        )
        with self._exposure_context_cache_lock:
            regressed = self._benchmark_context_at is not None and at < self._benchmark_context_at
            if not regressed:
                self._benchmark_context_at = at
        scope = (
            # A backwards read inside a valid publication window rebuilds
            # canonically. It cannot hit a context validated at a later time.
            object()
            if regressed
            else (
                projection.policy.revision_digest,
                budget.currency,
                scoped_witness(db, key, portfolio, needs_members=needs_members),
            )
        )
        token = _scope.set(scope)
        try:
            return super()._exposure_context_cached(
                db, key, enrollment, projection, checkpoint, budget, at, evidence
            )
        finally:
            _scope.reset(token)

    def _prepare_from_account(
        self, admission: PolicyAdmission, state: policy_ledger._ReadyAccount
    ) -> Any:
        with self._exposure_context_cache_lock:
            latest = self._benchmark_context_at
        token = _ready.set(state if latest is not None and state.at >= latest else None)
        witness = _read_witness.set(None)
        try:
            return super()._prepare_from_account(admission, state)
        finally:
            _read_witness.reset(witness)
            _ready.reset(token)


@contextmanager
def scoped_preflight() -> Iterator[Counter[str]]:
    """Install hooks in the standalone cell process, with thread-local scope."""
    counts: Counter[str] = Counter()

    def generation(db: sqlite3.Connection) -> Any:
        scope = _scope.get()
        return canonical_generation(db) if scope is None else scope

    def read_versions(db: sqlite3.Connection, key: str, portfolio: str) -> tuple[int, int, int]:
        current = versions(db, key, portfolio)
        if _ready.get() is not None:
            _read_witness.set((db, key, portfolio, current))
        return current

    def evaluate(
        db: sqlite3.Connection,
        key: str,
        admission: Any,
        enrolled: Any,
        projection: Any,
        checkpoint: Any,
        budget: Any,
        account_used: Any,
        portfolio_used: Any,
        at: datetime,
        lease: Any,
        expiry: datetime,
        **kwargs: Any,
    ) -> Any:
        state = _ready.get()
        if state is not None:
            # The ready state can only come from ScopedLedger's canonical
            # builder, which checked publication bounds at state.at. The
            # current preflight still checks the session, head and deadline.
            witness = _read_witness.get()
            if (
                state.at <= at < state.expires
                and witness == (db, key, budget.portfolio_id, state.version)
                and account_used == state.account_used
                and portfolio_used == state.portfolio_used
                and budget == state.budget
                and checkpoint == state.checkpoint
            ):
                kwargs["context"] = state.exposure
                counts["context_reused"] += 1
            else:
                counts["canonical_fallback"] += 1
        return canonical_authorize(
            db,
            key,
            admission,
            enrolled,
            projection,
            checkpoint,
            budget,
            account_used,
            portfolio_used,
            at,
            lease,
            expiry,
            **kwargs,
        )

    with (
        patch.object(policy_ledger, "generation", generation),
        patch.object(policy_ledger, "versions", read_versions),
        patch.object(policy_ledger, "authorize_integrated", evaluate),
    ):
        yield counts


class GroupedLedger(GuardianLedger):
    """Verify intended cohort membership in the existing write transaction."""

    def _write_batch(
        self, operation: Callable[[sqlite3.Connection], list[LedgerResult]]
    ) -> list[LedgerResult]:
        witness = _cohort.get()
        if witness is None:
            return super()._write_batch(operation)
        expected, group_size = witness

        def write(db: sqlite3.Connection) -> list[LedgerResult]:
            keys = tuple(key for key, _ in expected)
            placeholders = ",".join("?" for _ in keys)
            actual = dict(
                db.execute(
                    f"SELECT id,portfolio_id FROM accounts WHERE id IN ({placeholders})", keys
                )
            )
            if actual != dict(expected):
                return [LedgerResult("denied", "benchmark_cohort_membership_changed")] * group_size
            return operation(db)

        return super()._write_batch(write)


def cohorts(
    keys: tuple[str, ...], portfolios: tuple[str | None, ...], cap: int
) -> tuple[tuple[int, ...], ...] | None:
    if None in portfolios or len(set(keys)) != len(keys):
        return None
    groups: dict[str | None, list[int]] = {}
    for index, portfolio in enumerate(portfolios):
        groups.setdefault(portfolio, []).append(index)
    if any(len(group) > cap for group in groups.values()):
        return None
    return tuple(tuple(group) for group in groups.values())


def reserve_cohorts(
    ledger: GroupedLedger,
    writer: PriorityGuardianWriter,
    offers: tuple[PolicyAdmission, ...],
    cap: int,
    *,
    before: Callable[[int], None] = lambda index: None,
) -> tuple[QueuedOutcome, ...]:
    keys = tuple(_account_key(offer.request.session.account) for offer in offers)
    mapping = ledger._account_portfolios(keys)
    groups = cohorts(keys, mapping, cap) if mapping is not None else None
    if groups is None or mapping is None:
        refused = QueuedOutcome(
            LedgerResult("denied", "benchmark_cohort_outside_bound"), None, None
        )
        return (refused,) * len(offers)
    results = [QueuedOutcome(LedgerResult("busy", "benchmark_unattempted"), None, None)] * len(
        offers
    )
    cache = PreparedAccounts(ledger)
    expected = tuple(
        (key, portfolio)
        for key, portfolio in zip(keys, mapping, strict=True)
        if portfolio is not None
    )
    for number, indices in enumerate(groups):
        before(number)
        members = tuple(offers[index] for index in indices)
        for member in members:
            cache.refresh(member.request.session.account)
        batch = cache.prepare(members)

        def commit(
            batch: _PreparedBatch = batch,
        ) -> tuple[LedgerResult, ...]:
            token = _cohort.set((expected, batch.size))
            try:
                return batch.commit()
            finally:
                _cohort.reset(token)

        note = writer._submit(commit, protective=False, timeout=5, batch_size=len(indices))
        outcome = note.batch or (note.result,) * len(indices)
        if len(outcome) != len(indices):
            if len(outcome) == 1 and outcome[0].reason in {
                "policy_batch_expired",
                "guardian_expired_at_commit",
            }:
                outcome *= len(indices)
            else:
                outcome = (LedgerResult("unknown", "benchmark_group_cardinality_uncertain"),) * len(
                    indices
                )
        for index, result in zip(indices, outcome, strict=True):
            results[index] = replace(
                note, result=result, batch=(), completed_ns=note.completed_ns or perf_counter_ns()
            )
        if any(
            result.status == "unknown" or result.reason == "benchmark_cohort_membership_changed"
            for result in outcome
        ):
            break
    return tuple(results)


@dataclass(frozen=True)
class ReplayClock:
    at: datetime

    def now_utc(self) -> datetime:
        return self.at

    def monotonic_ns(self) -> int:
        return perf_counter_ns()


class ShadowReplay:
    """Capture immutable store cuts outside the offer windows and compare later."""

    def __init__(self, path: Path, shadow: dict[str, Any]) -> None:
        self.path = path
        self.shadow = shadow
        self.samples: list[tuple[GuardianLedger, GuardianLedger, Any, Any, Any]] = []
        self.capture_ns = 0

    def snapshot(self, ledger: GuardianLedger, label: str) -> GuardianLedger:
        started = perf_counter_ns()
        output = self.path.with_suffix(f".{label}.sqlite")
        with ledger._connect() as source, closing(sqlite3.connect(output)) as snapshot:
            source.backup(snapshot)
        self.capture_ns += perf_counter_ns() - started
        return GuardianLedger(output, ReplayClock(ledger._clock.now_utc()), ledger.trust)

    def replay(self) -> int:
        started = perf_counter_ns()
        for before, after, original, successor, row in self.samples:
            reference = self.shadow["capture"](before, original)
            observation = self.shadow["compare"](after, original, successor, reference)
            if row["status"] == "unknown":
                observation = replace(
                    observation,
                    outcome="withheld",
                    reason="original_terminal_uncertain",
                    expires=None,
                )
            row["shadow"] = {
                "original_terminal": {"status": row["status"], "reason": row["reason"]},
                "original_capture": asdict(reference.decision),
                "original_admission": reference.admission,
                "successor_admission": self.shadow["record_digest"](successor),
                "comparison": asdict(observation),
            }
        return perf_counter_ns() - started
