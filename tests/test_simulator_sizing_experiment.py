"""The experimental calculator remains a non-authorizing offline preview."""

import runpy
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from trishul.contracts.rule_evidence import Interval, record_digest
from trishul.risk_authority.sizing import size_position
from trishul.simulator.sizing_experiment import (
    ExperimentalSizingPolicy,
    compare_quote_sizing,
    register_reviewed_policy,
)

FIXTURE = runpy.run_path(str(Path(__file__).parent / "unit/test_multi_account.py"))
NOW = FIXTURE["NOW"]


def test_quote_policy_preview_matches_reference_and_denies_changed_scope():
    request = FIXTURE["fixture"]()
    sizing = request.sizing
    policy = ExperimentalSizingPolicy(
        schema_version=1,
        policy_id="fixture-policy",
        revision="1",
        account=request.session.account,
        firm_scope_digest=record_digest(request.binding.scope),
        strategy=request.signal.strategy,
        instrument_digest=record_digest(sizing.instrument),
        currency="USD",
        valid=Interval(schema_version=1, start=NOW, end=NOW + timedelta(minutes=2)),
        revoked_at=None,
        max_quantity=Decimal(1),
        min_stop_distance=Decimal("0.5"),
        max_stop_distance=Decimal(2),
        max_fee_per_lot=Decimal(0),
        max_fixed_fee=Decimal(0),
        max_slippage_buffer=Decimal(0),
        margin_per_lot=Decimal(5),
        max_stress_loss=Decimal(10),
        provenance="synthetic_fixture",
    )

    def check(
        item,
        *,
        active=policy,
        account=request.session.account,
        margin=Decimal(100),
        desired=Decimal(1),
    ):
        return compare_quote_sizing(
            active,
            account,
            record_digest(request.binding.scope),
            request.signal.strategy,
            item,
            "buy",
            desired,
            margin,
            NOW,
        )

    for price in (Decimal(100), Decimal(101), Decimal(102)):
        candidate = sizing.model_copy(update={"entry": price, "stop": price - 1})
        assert check(candidate) == size_position(candidate, "buy", "USD", Decimal(10), NOW)
        assert check(candidate).size.quantity == Decimal(1)

    assert check(sizing, active=policy.model_copy(update={"revoked_at": NOW})).size is None
    assert (
        check(
            sizing, account=request.session.account.model_copy(update={"account_id": "other"})
        ).size
        is None
    )
    assert check(sizing, margin=Decimal(4)).size is None
    assert check(sizing, desired=Decimal(2)).size is None
    assert check(sizing, desired=Decimal("0.5")).size is None
    assert check(sizing.model_copy(update={"stop": Decimal(98)})).size is None
    assert check(sizing.model_copy(update={"round_trip_fee_per_lot": Decimal(1)})).size is None
    for changes in (
        {"max_fee_per_lot": Decimal(-1)},
        {"min_stop_distance": Decimal(3)},
        {"revoked_at": NOW - timedelta(seconds=1)},
        {"account": request.session.account.model_copy(update={"environment": "live"})},
    ):
        with pytest.raises(ValueError):
            ExperimentalSizingPolicy.model_validate(policy.model_copy(update=changes))
    with pytest.raises(ValueError):
        check(sizing.model_copy(update={"expires_at": NOW}))


def test_policy_evidence_requires_scoped_review_and_survives_reopen(tmp_path):
    from trishul.risk_authority.guardian import GuardianLedger
    from trishul.risk_authority.integration_store import get

    guardian = runpy.run_path(str(Path(__file__).parent / "unit/test_guardian.py"))
    fixture = guardian["FIXTURE"]
    ledger, clock, (ready,) = guardian["use"](tmp_path / "risk.sqlite", fixture["prepare"]())
    scope = ready.enrollment.scope
    request = ready.request
    policy = ExperimentalSizingPolicy(
        schema_version=1,
        policy_id="scoped",
        revision="1",
        account=request.session.account,
        firm_scope_digest=record_digest(scope),
        strategy=request.signal.strategy,
        instrument_digest=record_digest(request.sizing.instrument),
        currency="USD",
        valid=Interval(schema_version=1, start=NOW, end=NOW + timedelta(minutes=1)),
        revoked_at=None,
        max_quantity=Decimal(1),
        min_stop_distance=Decimal("0.5"),
        max_stop_distance=Decimal(2),
        max_fee_per_lot=Decimal(0),
        max_fixed_fee=Decimal(0),
        max_slippage_buffer=Decimal(0),
        margin_per_lot=Decimal(5),
        max_stress_loss=Decimal(10),
        provenance="synthetic_fixture",
    )
    approval = guardian["review"](ready, policy, "policy-review")
    wrong = approval.model_copy(update={"reviewer": guardian["OWNER"]})
    assert (
        register_reviewed_policy(ledger, scope, policy, wrong, guardian["OWNER"]).status == "denied"
    )
    assert (
        register_reviewed_policy(ledger, scope, policy, approval, guardian["OWNER"]).status
        == "committed"
    )
    reopened = GuardianLedger(tmp_path / "risk.sqlite", clock, ledger.trust)
    with reopened._connect() as connection:
        assert get(connection, record_digest(policy), ExperimentalSizingPolicy) == policy
    assert (
        register_reviewed_policy(reopened, scope, policy, approval, guardian["OWNER"]).status
        == "denied"
    )
