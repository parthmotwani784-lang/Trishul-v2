"""Deterministic comparisons against durable synthetic Guardian state."""

import runpy
from contextlib import closing
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from sqlite3 import connect

import pytest

from trishul.contracts.policy_integration import ExposureMember
from trishul.contracts.rule_evidence import record_digest
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.ledger import _account_key
from trishul.shiva.execution import Shiva
from trishul.shiva.simulator import SimulatedBroker

ROOT = Path(__file__).resolve().parents[2]
BENCH = runpy.run_path(str(ROOT / "scripts/benchmark_integrated_guardian.py"))
SHADOW = runpy.run_path(str(ROOT / "scripts/p77_guardian_shadow.py"))
CASES = (
    ("coherent_successor", "same_effect_under_current_predicates"),
    ("shared_cut", "same_effect_under_current_predicates"),
    ("proposed_quantity", "proposal_or_policy_changed"),
    ("unknown_frame", "unverified_operational_evidence"),
    ("mixed_epoch", "exposure_unreconciled"),
    ("half_pair", "guardian_exposure_unavailable"),
    ("other_session", "session_changed"),
    ("fence", "stale_fence"),
    ("disconnect", "guardian_hold"),
    ("kill_then_reset", "guardian_material_history"),
    ("guardian_policy", "material_guardian_policy_changed"),
    ("active_protection", "active_protection"),
    ("expired", "original_window_closed"),
    ("replayed", "original_effect_already_recorded"),
)


def snapshot(ledger):
    with ledger._connect() as db:
        db.execute("BEGIN")
        return tuple(db.iterdump())


def scenario(path, name):
    count = 2 if name in {"mixed_epoch", "other_session", "shared_cut"} else 1
    ledger, items, books, parts, env = BENCH["seed"](
        path,
        count,
        int(name == "active_protection"),
        name in {"mixed_epoch", "shared_cut"},
        "manual",
        False,
    )
    reader = GuardianLedger(path, ledger._clock, ledger.trust)
    admission = env["FIXTURE"]["admission"]
    ready = items[-1]
    original = admission(ready, parts[-1][1])
    reference = SHADOW["capture"](reader, original)
    assert reference.decision.reason == "predicates_pass"
    assert reference.decision.effect.liability > 0
    previous_time = ready.clock.at
    if name != "shared_cut":
        ready.clock.at += timedelta(seconds=2)
    env["coherent_fixture"] = True
    if name == "kill_then_reset":
        assert env["control"](ledger, ready, "kill", "shadow-latch").status == "committed"
        ready.clock.at += timedelta(seconds=1)
    if name == "liability":
        books[-1] = (
            ExposureMember(
                schema_version=1,
                obligation="fixture-other-position",
                kind="position",
                group="fixture-idea",
                instrument_id=ready.request.signal.instrument_id,
                side="long",
                quantity="1",
                risk="895",
            ),
        )
    if name == "shared_cut":
        # Keep event time fixed to isolate cohort-wide changes in predecessor identity.
        publication = env["portfolio_publication_fixture"](
            ledger, [(item, pair, obs) for item, (_, pair, obs) in zip(items, parts, strict=True)]
        )
        assert ledger.publish_complete_portfolio(publication).status == "committed"
        for index, (item, (_, registry, reconciliation, obs)) in enumerate(
            zip(items, publication, strict=True)
        ):
            item.checkpoint = ledger.checkpoint(item.enrollment.scope)
            parts[index] = parts[index][0], (registry, reconciliation), obs
    elif name == "half_pair":
        feed = parts[-1][1][0]
        changed = feed.model_copy(update={"sequence": feed.sequence + 1})
        assert ledger.observe_exposure(changed).status == "committed"
    elif name != "replayed":
        stages = BENCH["maintain"](ledger, items, books, parts, env)
        assert all(stage["status"] == "committed" for stage in stages)
    successor = admission(ready, parts[-1][1])
    if name == "replayed":
        ready.clock.at = previous_time
        assert ledger.reserve_policy(original).status == "committed"
    elif name == "unknown_frame":
        successor = successor.model_copy(update={"frame": "f" * 64})
    elif name == "proposed_quantity":
        successor = successor.model_copy(update={"desired_quantity": original.desired_quantity / 2})
    elif name == "other_session":
        successor = admission(items[0], parts[0][1])
    elif name == "fence":
        with ledger._connect() as db:
            lease, _ = ledger._lease(db, _account_key(ready.request.session.account))
        assert ledger.revoke_lease(lease).status == "committed"
    elif name == "disconnect":
        _, reports, head = parts[-1]
        observation = env["observation"](
            ready,
            reports,
            sequence=head.sequence + 1,
            predecessor=record_digest(head),
            connected=False,
        )
        assert ledger.observe_guardian(observation).status == "committed"
    elif name == "kill_then_reset":
        assert env["control"](ledger, ready, "reset", "shadow-reset").status == "committed"
    elif name == "guardian_policy":
        policy, reports, head = parts[-1]
        change = policy.model_copy(
            update={
                "predecessor": record_digest(policy),
                "minimum_free_margin": policy.minimum_free_margin + 1,
            }
        )
        approval = env["review"](ready, change, "shadow-policy", at=ready.clock.at)
        assert ledger.configure_guardian(change, approval, env["OWNER"]).status == "committed"
        observation = env["observation"](
            ready, reports, sequence=head.sequence + 1, predecessor=record_digest(head)
        )
        assert ledger.observe_guardian(observation).reason == "guardian_reviewed_reset_required"
        ready.clock.at += timedelta(seconds=1)
        renewed = env["observation"](
            ready,
            reports,
            sequence=observation.sequence + 1,
            predecessor=record_digest(observation),
        )
        assert ledger.observe_guardian(renewed).status == "committed"
        assert env["control"](ledger, ready, "reset", "shadow-policy-reset").status == "committed"
    elif name == "expired":
        ready.clock.at = reference.decision.expires
    elif name == "active_protection":
        BENCH["protect_once"](ledger, ready, parts[-1], books[-1][0], env)

    if name == "coherent_successor":
        with ledger._connect() as db:
            Shiva._schema(db)
    before = snapshot(ledger)
    comparison = SHADOW["compare"](reader, original, successor, reference)
    assert snapshot(ledger) == before
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    recovery = reopened.reconcile(original.request)
    assert recovery.status == ("replayed" if name == "replayed" else "absent")
    if name == "coherent_successor":
        broker = SimulatedBroker()
        simulated = Shiva(reopened, broker)
        before_dispatch = snapshot(reopened)
        result = simulated.submit(original.request.session.account, original.request.intent_id)
        assert (result.status, result.reason) == ("denied", "durable_authorization_required")
        assert broker.calls == 0
        assert snapshot(reopened) == before_dispatch

    # Observe the actual original terminal decision only on a disposable copy.
    duplicate = path.with_suffix(".copy.sqlite")
    with ledger._connect() as db, closing(connect(duplicate)) as copy:
        db.backup(copy)
    authority = GuardianLedger(duplicate, ledger._clock, ledger.trust).reserve_policy(original)
    original_cut = asdict(reference)
    original_cut.pop("_authority")
    return {
        "scenario": name,
        "original_cut": original_cut,
        "original_evidence": evidence(original),
        "supplied_evidence": evidence(successor),
        "original_terminal": {"status": authority.status, "reason": authority.reason},
        "comparison": asdict(comparison),
        "reopen": recovery.status,
    }


def evidence(offer):
    return {
        "admission": record_digest(offer),
        "checkpoint": offer.checkpoint,
        "registry": offer.registry,
        "reconciliation": offer.reconciliation,
        "frame": offer.frame,
        "snapshot_at": offer.request.snapshot.observed_at,
        "snapshot_expires": offer.request.snapshot.expires_at,
        "request_expires": offer.request.expires_at,
        "sizing_expires": offer.request.sizing.expires_at,
    }


@pytest.mark.integration
@pytest.mark.parametrize(("name", "expected"), CASES)
def test_shadow_scenarios(tmp_path, name, expected):
    report = scenario(tmp_path / "shadow.sqlite", name)
    comparison = report["comparison"]
    assert comparison["reason"] == expected
    if name in {"coherent_successor", "shared_cut"}:
        assert comparison["outcome"] == "same_effect"
        assert comparison["current"]["effect"] == report["original_cut"]["decision"]["effect"]
        assert comparison["expires"] <= report["original_cut"]["decision"]["expires"]
        assert comparison["original"]["reason"] == "guardian_evidence_changed"
        assert report["original_terminal"] == {
            "status": "denied",
            "reason": "guardian_evidence_changed",
        }
    else:
        assert comparison["outcome"] == "withheld"
        assert comparison["expires"] is None


@pytest.mark.integration
def test_current_liability_withholds_the_original_effect(tmp_path):
    report = scenario(tmp_path / "numeric.sqlite", "liability")
    comparison = report["comparison"]
    assert comparison["constraints"]["account_external"] == 895
    assert comparison["outcome"] == "withheld"
    assert comparison["reason"] in {
        "strictest_policy_headroom",
        "no_discrete_profile_satisfies_policy",
        "guardian_internal_drawdown_buffer",
        "economic_effect_changed",
        "no_validated_profile_fits",
    }


@pytest.mark.integration
def test_shadow_connection_refuses_mutation(tmp_path, monkeypatch):
    path = tmp_path / "readonly.sqlite"
    ledger, (ready,), _, parts, env = BENCH["seed"](path, 1, 0, False, "manual", False)
    reader = GuardianLedger(path, ledger._clock, ledger.trust)
    offer = env["FIXTURE"]["admission"](ready, parts[0][1])
    reference = SHADOW["capture"](reader, offer)

    def unexpected_write(db, *args, **kwargs):
        db.execute("DELETE FROM reservations")

    before = snapshot(ledger)
    monkeypatch.setattr(reader, "_evaluate_admission", unexpected_write)
    result = SHADOW["compare"](reader, offer, offer, reference)
    assert (result.outcome, result.reason) == ("withheld", "shadow_evidence_unavailable")
    assert snapshot(ledger) == before
