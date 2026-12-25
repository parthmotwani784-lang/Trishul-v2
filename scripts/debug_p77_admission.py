"""Debug script: trace why authorize_integrated returns exposure_unreconciled."""
from __future__ import annotations

import json
import runpy
import sqlite3
import sys
import time
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from trishul.contracts.policy_integration import ExposureFeed, PolicyAdmission
from trishul.contracts.rule_evidence import canonical_bytes, record_digest
from trishul.risk_authority.eligibility import allocation_intent_id
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.ledger import LedgerResult, _account_key
from trishul.risk_authority.exposure_index import account_exposure, reconciliation_pending
from trishul.risk_authority.policy_checks import authorize_integrated, exposure_context
from trishul.risk_authority.ledger_schema import GUARDIAN_VERSION

TESTS_DIR = Path(__file__).resolve().parents[1] / "tests" / "unit"
SCRIPTS_DIR = Path(__file__).resolve().parent

FIXTURE = runpy.run_path(str(TESTS_DIR / "test_policy_integration.py"))
NOW = FIXTURE["NOW"]
OPEN = FIXTURE["OPEN"]
V = FIXTURE["V"]
ARCHIVE_SCOPE = FIXTURE["ARCHIVE_SCOPE"]

test_multi = runpy.run_path(str(TESTS_DIR / "test_multi_account.py"))
TestClock = test_multi["TestClock"]

ARMS = runpy.run_path(str(SCRIPTS_DIR / "benchmark_p77_arms.py"))
install_rolling_capacity = ARMS["install_rolling_capacity"]


def main():
    clock = TestClock()

    kit = FIXTURE["prepare"]()
    scopes = (ARCHIVE_SCOPE, FIXTURE["record_digest"](kit.scope))
    actors = (
        FIXTURE["ActorScope"](**V, actor="owner-proposer", role="proposer", scopes=scopes, synthetic_only=True),
        FIXTURE["ActorScope"](**V, actor="fixture-reviewer", role="reviewer", scopes=scopes, synthetic_only=True),
    )
    trust = FIXTURE["IntegrationTrust"](
        **V,
        actors=actors,
        manifests=(FIXTURE["record_digest"](kit.coverage),),
        authorities=(FIXTURE["record_digest"](kit.authority),),
        registry_actor="registry-feed",
        reconciliation_actor="reconciliation-feed",
        checkpoint_actor="checkpoint-feed",
        archive_scope=ARCHIVE_SCOPE,
    )

    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as f:
        path = Path(f.name)

    try:
        ledger = GuardianLedger(path, clock, trust, busy_ms=200)
        ledger.initialize()
        ledger.enable_account_management()
        ledger.enable_policy_integration()
        ledger.enable_guardian()

        ready = FIXTURE["install"](ledger, clock, kit)
        assert ready is not None

        p = ready.request
        scope = ready.enrollment.scope
        key = _account_key(p.session.account)
        portfolio_id = "bench-portfolio"
        now = ready.clock.at
        hour = FIXTURE["HOUR"]

        # Free kit account
        with ledger._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE accounts SET reserved='0', committed='0' WHERE id=?", (key,))
            db.execute("COMMIT")

        # Install rolling capacity
        result = install_rolling_capacity(ledger)
        assert result.status in {"committed", "replayed"}

        # Add one occupied account directly
        with ledger._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT INTO portfolios (id, revision, currency, ceiling, reserved, committed) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("bench-portfolio", "1", "USD", "10000000", "0", "0"),
            )
            account_id = "bench-acct-000"
            db.execute(
                "INSERT INTO accounts (id, config, portfolio_id, reserved, committed) "
                "VALUES (?, ?, ?, ?, ?)",
                (account_id, b'{"symbol": "TEST"}', "bench-portfolio", "0", "0"),
            )
            db.execute(
                "INSERT INTO verified_exposure (account, portfolio, enrollment, session, registry, "
                "reconciliation, sequence, as_of, starts, expires, currency, external, state) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready')",
                (
                    account_id, "bench-portfolio", "0" * 64, "0" * 64, "0" * 64, "0" * 64,
                    1, "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00",
                    "2026-12-31T23:59:59+00:00", "USD", "0",
                ),
            )
            db.execute(
                "INSERT INTO rolling_claims (account, intent, digest, request, state) "
                "VALUES (?, ?, ?, ?, 'pending')",
                (account_id, "occupied-intent-0", "occupied-digest-0", b'{"signal": "occupied"}'),
            )
            db.execute(
                "INSERT INTO reservations (account, intent, request_digest, request, "
                "decision, reservation, reserved, committed, filled, status, broker_order, last_event) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    account_id, "occupied-intent-0", "occupied-digest-0",
                    b'{"signal": "occupied"}', b'{"approved": True}', b'{"reserved": True}',
                    "0", "0", "0", "reserved", None, None,
                ),
            )
            db.execute("COMMIT")

        # Integration feeds
        registry_digest = None
        reconciliation_digest = None
        with ledger._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for feed_name in ("registry", "reconciliation"):
                feed_at = ready.checkpoint.latest.observation.event_at
                spread = ExposureFeed(
                    **V,
                    feed=feed_name,
                    authority=f"{feed_name}-feed",
                    scope=scope,
                    session=p.session,
                    venue=ready.enrollment.venue,
                    currency=scope.binding.scope.currency,
                    units=ready.enrollment.units,
                    sequence=1,
                    as_of=feed_at,
                    received_at=now,
                    expires_at=now + hour,
                    members=(),
                    complete=True,
                )
                payload = canonical_bytes(spread)
                digest = sha256(payload).hexdigest()
                if feed_name == "registry":
                    registry_digest = digest
                else:
                    reconciliation_digest = digest
                db.execute(
                    "INSERT OR IGNORE INTO integration_records VALUES(?,?,?)",
                    ("ExposureFeed", digest, payload),
                )
                db.execute(
                    """INSERT INTO integration_feeds VALUES(?,?,?,?)
                       ON CONFLICT(account,feed)
                       DO UPDATE SET sequence=excluded.sequence,digest=excluded.digest""",
                    (key, feed_name, 1, digest),
                )
            db.execute("COMMIT")

        # verified_exposure for kit account
        with ledger._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT OR REPLACE INTO verified_exposure (account, portfolio, enrollment, session, registry, "
                "reconciliation, sequence, as_of, starts, expires, currency, external, state) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready')",
                (
                    key, portfolio_id, record_digest(ready.enrollment), record_digest(p.session),
                    registry_digest, reconciliation_digest, 1,
                    now.isoformat(), now.isoformat(),
                    (now + timedelta(hours=24)).isoformat(), "USD", "0",
                ),
            )
            db.execute("COMMIT")

        # Guardian
        from trishul.contracts.guardian import GuardianObservation, GuardianQuote
        from trishul.risk_authority.guardian import GuardianPolicy

        policy = GuardianPolicy(
            **V, scope=ready.enrollment.scope, enrollment=record_digest(ready.enrollment),
            predecessor=None, valid_until=now + hour, max_evidence_age_seconds=120,
            minimum_free_margin="50", drawdown_buffer="0", protection=("cancel", "reduce"),
        )
        approval = FIXTURE["signed"](policy, record_digest(ready.enrollment.scope),
                                     f"guardian-config-{p.session.account.account_id}")
        result = ledger.configure_guardian(policy, approval, "owner-proposer")
        assert result.status == "committed", f"configure_guardian: {result}"

        quote = GuardianQuote(
            **V, instrument=p.signal.instrument_id, observed_at=p.sizing.observed_at,
            expires_at=now + timedelta(minutes=2),
            bid=p.sizing.entry - Decimal("0.1"), ask=p.sizing.entry,
        )

        observation = GuardianObservation.model_validate(
            dict(
                **V, session=p.session, feed="checkpoint-feed", sequence=1, predecessor=None,
                event_at=now, received_at=now, expires_at=now + timedelta(minutes=2),
                checkpoint=record_digest(ready.checkpoint), registry=registry_digest,
                reconciliation=reconciliation_digest, connected=True,
                available_margin=p.snapshot.available_margin, quotes=(quote,),
            )
        )
        result = ledger.observe_guardian(observation)
        assert result.status == "committed", f"observe_guardian: {result}"

        candidate = PolicyAdmission(
            **V, request=p, enrollment=record_digest(ready.enrollment),
            policy=ready.checkpoint.policy_digest, checkpoint=record_digest(ready.checkpoint),
            registry=registry_digest, reconciliation=reconciliation_digest,
            frame=record_digest(ready.frame), profiles=tuple(map(record_digest, ready.profiles)),
            desired_quantity="1", group="fixture-idea",
        )

        # Now trace reserve_policy step by step
        from trishul.risk_authority.policy_ledger import PolicyLedger

        with ledger._connect() as db:
            db.execute("BEGIN")
            at = __import__("trishul.contracts.types", fromlist=["utc_datetime"]).utc_datetime(clock.now_utc())
            print(f"at={at}, stamp={__import__('trishul.risk_authority.exposure_index', fromlist=['stamp']).stamp(at)}")
            print(f"now.isoformat()={now.isoformat()}")
            print(f"checkpoint.event_at={ready.checkpoint.latest.observation.event_at}")
            print(f"key={key}")

            # Check _enrollment
            enrolled = ledger._enrollment(db, key, at)
            print(f"enrolled={enrolled}")
            if enrolled:
                print(f"  enrolled.digest={record_digest(enrolled)}")
                print(f"  enrolled.effective={enrolled.effective}")
                print(f"  enrolled.effective.covers(at)={enrolled.effective.covers(at)}")

            # Check _lease
            current = ledger._lease(db, key)
            print(f"lease={current}")

            # Check _budget_rows
            rows = ledger._budget_rows(db, key)
            print(f"rows={rows}")

            # Check _managed_eligibility
            lease, reason = ledger._managed_eligibility(db, key, p, at)
            print(f"managed_eligibility: lease={lease}, reason={reason}")

            # Check verified_exposure row
            row = db.execute(
                """SELECT registry,reconciliation,external,expires,sequence,state
                   FROM verified_exposure WHERE account=? AND enrollment=? AND session=?
                   AND starts<=? AND expires>? AND state='ready'""",
                (key, record_digest(enrolled), record_digest(p.session),
                 __import__('trishul.risk_authority.exposure_index', fromlist=['stamp']).stamp(at),
                 __import__('trishul.risk_authority.exposure_index', fromlist=['stamp']).stamp(at)),
            ).fetchone()
            print(f"verified_exposure row: {row}")

            # Check account_exposure
            indexed = account_exposure(db, key, enrolled, p.session, at)
            print(f"account_exposure: {indexed}")
            if indexed:
                print(f"  indexed.source.as_of={indexed.source.as_of}")
                print(f"  mark.event_at={ready.checkpoint.latest.observation.event_at}")
                print(f"  as_of match: {indexed.source.as_of == ready.checkpoint.latest.observation.event_at}")

            # Check reconciliation_pending
            from trishul.risk_authority.ledger import _exposure
            from trishul.contracts.risk import BudgetConfig
            budget = __import__('trishul.contracts.risk', fromlist=['BudgetConfig']).BudgetConfig
            budget_cfg = __import__('trishul.contracts.types', fromlist=['decode_contract']).decode_contract(
                BudgetConfig, rows[0]["config"]
            )
            print(f"budget.portfolio_id={budget_cfg.portfolio_id}")
            print(f"reconciliation_pending={reconciliation_pending(db, budget_cfg.portfolio_id, at)}")

            # Check _projection
            projection = ledger._projection(db, enrolled, at)
            print(f"projection={projection}")
            if projection:
                print(f"  projection.policy.revision_digest={projection[0].policy.revision_digest}")

            # Check checkpoint
            checkpoint = ledger._read_checkpoint(db, key)
            print(f"checkpoint={checkpoint}")
            if checkpoint:
                print(f"  checkpoint.policy_digest={checkpoint.policy_digest}")
                print(f"  checkpoint.latest.observation.event_at={checkpoint.latest.observation.event_at}")
                print(f"  checkpoint.latest.session={checkpoint.latest.session}")
                print(f"  checkpoint.known_at={checkpoint.known_at}")
                print(f"  checkpoint.latched={checkpoint.latched}")
                print(f"  checkpoint.enrollment_digest={checkpoint.enrollment_digest}")

            # Check _held
            held = ledger._held(db, key)
            print(f"held={held}")

            # Try authorize_integrated directly
            from trishul.contracts.risk import BudgetConfig as BC
            bc = __import__('trishul.contracts.types', fromlist=['decode_contract']).decode_contract(BC, rows[0]["config"])
            account_used = __import__('trishul.risk_authority.ledger', fromlist=['_exposure'])._exposure(rows[0]).total
            portfolio_used = __import__('trishul.risk_authority.ledger', fromlist=['_exposure'])._exposure(rows[1]).total
            print(f"account_used={account_used}, portfolio_used={portfolio_used}")

            plan = authorize_integrated(
                db, key, candidate, enrolled, projection[0], checkpoint,
                bc, account_used, portfolio_used, at, lease,
                ready.checkpoint.latest.observation.event_at + timedelta(minutes=5),
            )
            print(f"authorize_integrated result: authorization={plan.authorization is not None}, "
                  f"proof={plan.proof is not None}, reason={plan.reason}")

            db.execute("COMMIT")

    finally:
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
