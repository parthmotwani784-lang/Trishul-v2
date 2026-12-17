"""Read the ordered synthetic lifecycle from matching Guardian and venue evidence."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from hashlib import sha256

from ..contracts.execution import OrderIntent
from ..contracts.identity import AccountIdentity
from ..contracts.strategy_feedback import StrategyFeedback
from ..contracts.strategy_protection import StrategyProtection
from ..contracts.types import canonical_bytes, decode_contract
from ..risk_authority.guardian import GuardianLedger
from ..risk_authority.ledger import _account_key
from ..shiva import protected_fixture as fixture
from .protective_exit import Exit, ProtectiveReconciliationPending, read_exits


class LifecyclePending(ValueError):
    """Durable evidence exists but its original effect still needs reconciliation."""


@dataclass(frozen=True, slots=True)
class Authorization:
    boundary: int
    alias: str
    accepted_at: datetime
    authorized_at: datetime
    intent: OrderIntent
    protection: StrategyProtection


@dataclass(frozen=True, slots=True)
class Receipt:
    boundary: int
    authorization: Authorization
    evidence: StrategyFeedback


def history(
    ledger: GuardianLedger, accounts: dict[str, AccountIdentity]
) -> tuple[Authorization | Receipt | Exit, ...]:
    ordered: list[Authorization | Receipt | Exit] = []
    with ledger._connect() as db:
        db.execute("BEGIN")
        ledger._guardian_schema(db)
        if not fixture.exists(db, "a24_protection_bindings"):
            if any(
                fixture.exists(db, name)
                for name in (
                    "a24_signal_acceptance",
                    "a24_authorization_evidence",
                    "shiva_brackets",
                )
            ):
                raise ValueError("protected lifecycle binding table missing")
            return ()
        for alias, account in accounts.items():
            key = _account_key(account)
            # The union also makes an authorization with a missing binding visible.
            table = "a24_authorization_evidence"
            extra = (
                " UNION SELECT intent FROM a24_authorization_evidence WHERE account=:key"
                if fixture.exists(db, table)
                else ""
            )
            if fixture.exists(db, "a24_signal_acceptance"):
                extra += " UNION SELECT intent FROM a24_signal_acceptance WHERE account=:key"
            if fixture.exists(db, "shiva_brackets"):
                extra += " UNION SELECT intent FROM shiva_brackets WHERE account=:key"
            ids = db.execute(
                "SELECT intent FROM a24_protection_bindings WHERE account=:key"
                + extra
                + " LIMIT 4097",
                {"key": key},
            ).fetchall()
            if len(ids) > 4096:
                raise ValueError("protected intent history exceeds recovery capacity")
            for (intent_id,) in ids:
                intent_row = db.execute(
                    "SELECT payload FROM intents WHERE account=? AND id=?", (key, intent_id)
                ).fetchone()
                if intent_row is None:
                    raise ValueError("protected lifecycle intent missing")
                intent = decode_contract(OrderIntent, intent_row[0])
                linked = fixture.binding(db, intent)
                accepted = fixture.acceptance(db, intent)
                if linked is None or accepted is None or intent.session.account != account:
                    raise ValueError("protected lifecycle authorization is incomplete")
                protection, authorized_at = linked
                boundary, accepted_at, recorded_alias = accepted
                if (
                    recorded_alias != alias
                    or not protection.signal.observed_at <= accepted_at <= authorized_at
                ):
                    raise ValueError("protected lifecycle signal acceptance mismatch")
                authorization = Authorization(
                    boundary, alias, accepted_at, authorized_at, intent, protection
                )
                ordered.append(authorization)
                if len(ordered) > 16384:
                    raise ValueError("protected lifecycle exceeds recovery capacity")
                reports = db.execute(
                    "SELECT event,payload FROM broker_events WHERE account=? AND intent=? LIMIT 4097",
                    (key, intent_id),
                ).fetchall()
                venue = (
                    db.execute(
                        """SELECT sequence,boundary,event,payload FROM shiva_bracket_events
                           WHERE account=? AND intent=? ORDER BY sequence LIMIT 4097""",
                        (key, intent_id),
                    ).fetchall()
                    if fixture.exists(db, "shiva_bracket_events")
                    else []
                )
                claim = (
                    db.execute(
                        "SELECT payload,state FROM shiva_simulated_claims WHERE account=? AND intent=?",
                        (key, intent_id),
                    ).fetchone()
                    if fixture.exists(db, "shiva_simulated_claims")
                    else None
                )
                if len(venue) > len(reports):
                    raise LifecyclePending("protected fixture requires exact ledger reconciliation")
                if len(venue) > 4096 or len(reports) != len(venue):
                    raise ValueError("protected fixture requires exact ledger reconciliation")
                if not venue:
                    if claim:
                        raise LifecyclePending("original protected dispatch outcome unknown")
                    continue
                bracket = db.execute(
                    "SELECT payload FROM shiva_brackets WHERE account=? AND intent=?",
                    (key, intent_id),
                ).fetchone()
                if (
                    bracket is None
                    or bracket[0] != canonical_bytes(protection)
                    or claim is None
                    or tuple(claim) != (canonical_bytes(intent), "confirmed")
                ):
                    raise ValueError("protected fixture coverage or claim missing")
                receipts = dict(map(tuple, reports))
                prior = None
                for sequence, row in enumerate(venue, 1):
                    if (
                        row["sequence"] != sequence
                        or row["boundary"] < boundary
                        or prior is None
                        and row["boundary"] != boundary
                        or receipts.get("broker:" + row["event"]) != row["payload"]
                    ):
                        raise ValueError("protected fixture report chain mismatch")
                    report = fixture.validate_event(intent, protection, authorized_at, row, prior)
                    evidence = StrategyFeedback(
                        schema_version=1,
                        kind="strategy_feedback",
                        sequence=sequence,
                        protection=protection,
                        intent=intent,
                        report=report,
                        evidence_digest=sha256(row["payload"]).hexdigest(),
                    )
                    ordered.append(Receipt(row["boundary"], authorization, evidence))
                    if len(ordered) > 16384:
                        raise ValueError("protected lifecycle exceeds recovery capacity")
                    prior = report
                    boundary = row["boundary"]
                assert prior is not None
                try:
                    exits = read_exits(
                        db, intent, protection, alias, prior.cumulative_quantity or Decimal(0)
                    )
                except ProtectiveReconciliationPending as error:
                    raise LifecyclePending(str(error)) from error
                if any(exit.boundary < boundary for exit in exits):
                    raise ValueError("protective exit precedes entry evidence")
                ordered.extend(exits)
                if len(ordered) > 16384:
                    raise ValueError("protected lifecycle exceeds recovery capacity")
    return tuple(sorted(ordered, key=lambda item: item.boundary))
