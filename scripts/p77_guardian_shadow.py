"""Offline P7.7 evidence comparison. Results carry no reservation or dispatch authority."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, fields
from datetime import datetime
from decimal import Context, Decimal, localcontext
from zoneinfo import ZoneInfoNotFoundError

from trishul.contracts.guardian import GuardianObservation, GuardianState
from trishul.contracts.policy_integration import EvidenceFrame, PolicyAdmission
from trishul.contracts.risk import BudgetConfig
from trishul.contracts.rule_evidence import record_digest
from trishul.contracts.types import decode_contract, exact_decimal, utc_datetime
from trishul.risk_authority.eligibility import allocation_intent_id
from trishul.risk_authority.exposure_index import versions
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.guardian_store import admission_guard, record
from trishul.risk_authority.integration_store import get
from trishul.risk_authority.ledger import _account_key, _exposure


@dataclass(frozen=True, slots=True)
class Effect:
    quantity: Decimal
    liability: Decimal
    currency: str
    order_type: str
    limit_price: Decimal | None
    profile: str


@dataclass(frozen=True, slots=True)
class Constraints:
    revisions: tuple[int, int, int]
    account_limit: Decimal
    portfolio_limit: Decimal
    account_internal: Decimal
    portfolio_internal: Decimal
    account_external: Decimal | None
    portfolio_external: Decimal | None
    margin: Decimal | None
    guardian_room: Decimal | None
    exposure_at: datetime | None
    exposure_expires: datetime | None
    portfolio_expires: datetime | None
    portfolio_cuts: tuple[tuple[str | None, str | None, int], ...]
    guardian_head: str | None
    guardian_mode: str | None
    guardian_reason: str | None
    guardian_expires: datetime | None
    protection: tuple[tuple[str, int], ...]


@dataclass(frozen=True, slots=True)
class Decision:
    reason: str
    effect: Effect | None = None
    expires: datetime | None = None


@dataclass(frozen=True, slots=True)
class _Authority:
    registry_profile: str
    budget: str
    guardian_policy: str
    policy_approval: str
    approved_baseline: int
    watcher_versions: tuple[tuple[str, str], ...]
    portfolio_members: tuple[str, ...]
    quote: tuple[Decimal, Decimal]


@dataclass(frozen=True, slots=True)
class Reference:
    admission: str
    captured_at: datetime
    decision: Decision
    constraints: Constraints | None
    _authority: _Authority | None


@dataclass(frozen=True, slots=True)
class Comparison:
    at: datetime | None
    original: Decision
    current: Decision
    outcome: str
    reason: str
    changed_evidence: tuple[str, ...] = ()
    expires: datetime | None = None
    constraints: Constraints | None = None


@contextmanager
def _snapshot(ledger: GuardianLedger) -> Iterator[tuple[sqlite3.Connection, datetime]]:
    with (
        closing(
            sqlite3.connect(
                f"{ledger._uri}?mode=ro", uri=True, autocommit=True, timeout=ledger._busy_ms / 1000
            )
        ) as db,
        localcontext(Context(prec=512)),
    ):
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        ledger._guardian_schema(db)
        yield db, utc_datetime(ledger._clock.now_utc())


def _evaluate(
    ledger: GuardianLedger, db: sqlite3.Connection, offer: PolicyAdmission, at: datetime
) -> tuple[Decision, Constraints | None, _Authority | None]:
    req = offer.request
    key = _account_key(req.session.account)
    rows = ledger._budget_rows(db, key)
    if rows is None:
        return Decision("unregistered_account"), None, None
    account, portfolio = rows
    budget = decode_contract(BudgetConfig, account["config"])
    internal, shared = _exposure(account).total, _exposure(portfolio).total
    head = ledger._guardian_head(db, key)
    state = record(db, head, GuardianState) if head is not None else None
    observation = (
        record(db, state.observation, GuardianObservation)
        if state is not None and state.observation is not None
        else None
    )
    # Read the indexed witnesses for the report. The canonical evaluator decides
    # whether these rows are coherent, current and admissible.
    own = db.execute(
        "SELECT external,as_of,expires FROM verified_exposure WHERE account=?", (key,)
    ).fetchone()
    peer = db.execute(
        "SELECT external FROM verified_portfolio WHERE portfolio=?", (budget.portfolio_id,)
    ).fetchone()
    cuts = db.execute(
        """SELECT e.state,e.as_of,COUNT(*),MIN(e.expires)
           FROM accounts a LEFT JOIN verified_exposure e ON a.id=e.account
           WHERE a.portfolio_id=? GROUP BY e.state,e.as_of ORDER BY e.state,e.as_of""",
        (budget.portfolio_id,),
    ).fetchall()
    protection = tuple(
        (str(row[0]), int(row[1]))
        for row in db.execute(
            """SELECT p.status,COUNT(*) FROM guardian_protective p
               JOIN accounts a ON a.id=p.account WHERE a.portfolio_id=?
               AND p.status NOT IN ('reconciled','expired') GROUP BY p.status ORDER BY p.status""",
            (budget.portfolio_id,),
        )
    )
    revision = versions(db, key, budget.portfolio_id)
    guard, guardian_reason = admission_guard(db, key, budget.portfolio_id, req, offer, at)
    constraints = Constraints(
        revision,
        budget.account_limit,
        budget.portfolio_limit,
        internal,
        shared,
        exact_decimal(own[0]) if own is not None else None,
        exact_decimal(peer[0]) if peer is not None else None,
        observation.available_margin if observation is not None else None,
        guard.room if guard is not None else None,
        utc_datetime(own[1]) if own is not None else None,
        utc_datetime(own[2]) if own is not None else None,
        utc_datetime(cuts[0][3]) if len(cuts) == 1 and cuts[0][3] is not None else None,
        tuple((row[0], row[1], row[2]) for row in cuts),
        head,
        state.mode if state else None,
        state.reason if state else None,
        guard.expires if guard else state.valid_until if state else None,
        protection,
    )
    if ledger._stored_digest(db, key, req.intent_id) is not None:
        return Decision("original_effect_already_recorded"), constraints, None
    if db.execute(
        "SELECT 1 FROM reservations WHERE account=? AND status='unknown' LIMIT 1", (key,)
    ).fetchone():
        return Decision("unresolved_ack"), constraints, None
    if req.intent_id != allocation_intent_id(req.signal, req.session.account):
        return Decision("allocation_id_required"), constraints, None
    lease, reason = ledger._managed_eligibility(db, key, req, at)
    if lease is None:
        return Decision(reason), constraints, None
    if guard is None or state is None or observation is None:
        return Decision(guardian_reason), constraints, None
    sources: list[str] = []
    result, proof, reason = ledger._evaluate_admission(
        db,
        key,
        offer,
        budget.model_copy(update={"session": lease.session}),
        internal,
        shared,
        at,
        lease,
        watcher_dependencies=sources,
    )
    if result is None or proof is None or result.commit is None:
        return Decision(reason), constraints, None
    commit = result.commit
    expiry = min(
        guard.expires, proof.expires_at, commit.intent.expires_at, commit.reservation.expires_at
    )
    if not at < expiry:
        return Decision("stale_evidence"), constraints, None
    if commit.reservation.reserved_amount > guard.room:
        return Decision("guardian_internal_drawdown_buffer"), constraints, None
    profile = ledger._profile(db, key)
    quote = next((q for q in observation.quotes if q.instrument == req.signal.instrument_id), None)
    if profile is None or peer is None or own is None or quote is None:
        return Decision("current_constraints_unavailable"), constraints, None
    authority = _Authority(
        record_digest(profile),
        record_digest(budget),
        state.policy,
        proof.policy_approval,
        revision[2],
        tuple((source, ledger.watcher.health_version(db, source)) for source in sources),
        tuple(
            str(row[0])
            for row in db.execute(
                "SELECT id FROM accounts WHERE portfolio_id=? ORDER BY id", (budget.portfolio_id,)
            )
        ),
        (quote.bid, quote.ask),
    )
    return (
        Decision(
            "predicates_pass",
            Effect(
                commit.intent.quantity,
                commit.reservation.reserved_amount,
                commit.reservation.currency,
                commit.intent.order_type,
                commit.intent.limit_price,
                proof.selected_profile,
            ),
            expiry,
        ),
        constraints,
        authority,
    )


def capture(ledger: GuardianLedger, original: PolicyAdmission) -> Reference:
    """Capture a synthetic original offer at its original evidence cut."""
    with _snapshot(ledger) as (db, at):
        original = PolicyAdmission.model_validate(original)
        decision, constraints, authority = _evaluate(ledger, db, original, at)
        return Reference(record_digest(original), at, decision, constraints, authority)


def _history_reason(
    db: sqlite3.Connection, before: str, after: str, state: GuardianState, instrument: str
) -> str | None:
    predecessor = before
    baseline = record(db, before, GuardianState)
    if baseline.observation is None:
        return "guardian_history_unverified"
    obs = record(db, baseline.observation, GuardianObservation)
    quote = next((q for q in obs.quotes if q.instrument == instrument), None)
    if quote is None:
        return "guardian_history_unverified"
    revisions = db.execute(
        """SELECT digest FROM guardian_history WHERE account=? AND revision>? AND revision<=?
           ORDER BY revision LIMIT 129""",
        (_account_key(state.session.account), baseline.revision, state.revision),
    ).fetchall()
    if len(revisions) > 128:
        return "guardian_history_unsupported"
    for revision, (digest,) in enumerate(revisions, start=baseline.revision + 1):
        item = record(db, digest, GuardianState)
        if item.predecessor != predecessor or item.revision != revision:
            return "guardian_history_unverified"
        if (
            item.mode != "healthy"
            or item.latch is not None
            or item.policy != baseline.policy
            or item.session != baseline.session
        ):
            return "guardian_material_history"
        if item.observation is None:
            return "guardian_history_unverified"
        witness = record(db, item.observation, GuardianObservation)
        current = next((q for q in witness.quotes if q.instrument == instrument), None)
        if (
            not witness.connected
            or current is None
            or (current.bid, current.ask) != (quote.bid, quote.ask)
        ):
            return "guardian_material_quote_history"
        predecessor = digest
    return None if predecessor == after else "guardian_history_unverified"


def compare(
    ledger: GuardianLedger,
    original: PolicyAdmission,
    successor: PolicyAdmission,
    reference: Reference,
) -> Comparison:
    """Compare strict original and supplied successor against one current read snapshot."""
    try:
        original = PolicyAdmission.model_validate(original)
        successor = PolicyAdmission.model_validate(successor)
        with _snapshot(ledger) as (db, at):
            strict, original_facts, original_authority = _evaluate(ledger, db, original, at)
            if successor.request.session != original.request.session:
                return Comparison(
                    at,
                    strict,
                    Decision("successor_scope_unchecked"),
                    "withheld",
                    "session_changed",
                    constraints=original_facts,
                )
            current, facts, authority = (
                (strict, original_facts, original_authority)
                if successor == original
                else _evaluate(ledger, db, successor, at)
            )
            changed = tuple(
                name
                for name in ("checkpoint", "registry", "reconciliation", "frame")
                if getattr(original, name) != getattr(successor, name)
            )
            reason = _comparison_reason(
                db, at, original, successor, reference, current, facts, authority
            )
            expires = (
                min(reference.decision.expires, current.expires)
                if reason == "same_effect_under_current_predicates"
                and reference.decision.expires is not None
                and current.expires is not None
                else None
            )
            outcome = "same_effect" if expires is not None else "withheld"
            return Comparison(at, strict, current, outcome, reason, changed, expires, facts)
    except sqlite3.Error, ValueError, ArithmeticError, ZoneInfoNotFoundError:
        unavailable = Decision("shadow_evidence_unavailable")
        return Comparison(None, unavailable, unavailable, "withheld", unavailable.reason)


def _comparison_reason(
    db: sqlite3.Connection,
    at: datetime,
    original: PolicyAdmission,
    successor: PolicyAdmission,
    reference: Reference,
    current: Decision,
    facts: Constraints | None,
    authority: _Authority | None,
) -> str:
    if reference.admission != record_digest(original) or reference.decision.effect is None:
        return "original_effect_unverified"
    if (
        reference.decision.expires is None
        or not reference.captured_at <= at < reference.decision.expires
    ):
        return "original_window_closed"
    frozen = original.model_copy(
        update={
            "request": original.request.model_copy(update={"snapshot": successor.request.snapshot}),
            "checkpoint": successor.checkpoint,
            "registry": successor.registry,
            "reconciliation": successor.reconciliation,
            "frame": successor.frame,
        }
    )
    if frozen != successor:
        return "proposal_or_policy_changed"
    if current.effect is None:
        return current.reason
    if authority is None or reference._authority is None:
        return "material_authority_unverified"
    for field in fields(_Authority):
        if getattr(authority, field.name) != getattr(reference._authority, field.name):
            return f"material_{field.name}_changed"
    if current.effect != reference.decision.effect:
        return "economic_effect_changed"
    before = get(db, original.frame, EvidenceFrame)
    after = get(db, successor.frame, EvidenceFrame)
    if before is None or after is None:
        return "operational_frame_unverified"
    if (
        before.facts.model_copy(
            update={
                "observed_at": after.facts.observed_at,
                "known_at": after.facts.known_at,
            }
        )
        != after.facts
    ):
        return "operational_facts_changed"
    if facts is None or facts.guardian_head is None or reference.constraints is None:
        return "guardian_history_unverified"
    previous_head = reference.constraints.guardian_head
    if previous_head is None:
        return "guardian_history_unverified"
    if facts.protection or reference.constraints.protection:
        return "active_protection"
    state = record(db, facts.guardian_head, GuardianState)
    return (
        _history_reason(
            db, previous_head, facts.guardian_head, state, original.request.signal.instrument_id
        )
        or "same_effect_under_current_predicates"
    )
