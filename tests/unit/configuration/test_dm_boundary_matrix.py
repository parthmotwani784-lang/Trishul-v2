"""Cross-entry-point authority, state, recovery and transaction qualification."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest

from trishul.configuration.lifecycle import ConfigurationLifecycle
from trishul.configuration.store import ConfigurationStore
from trishul.contracts.config_management import (
    LEGAL_TRANSITIONS,
    AccountConfigPayload,
    SyntheticApplicationDelegate,
)


def payload():
    return AccountConfigPayload(
        alias="fixture",
        account_number="synthetic",
        broker="fixture",
        platform="fixture",
        server="fixture",
        environment="demo",
        account_type="personal",
        currency="USD",
    )


def at_state(tmp_path, state):
    store = ConfigurationStore(database_path=str(tmp_path / "config.sqlite"))
    store.create_draft(
        config_id="cfg",
        account_key="account",
        module="shiva",
        payload=payload(),
        operation_id="draft",
    )

    def move(target):
        return store.transition(
            "cfg", to_state=target, operation_id=f"event-{target}", reason="fixture"
        )

    if state == "draft":
        return store
    if state in {"validation_failed", "conflict"}:
        move(state)
        return store
    move("validated")
    if state == "validated":
        return store
    if state == "awaiting_approval":
        move(state)
        return store
    if state == "rejected":
        move(state)
        return store
    move("approved")
    if state == "approved":
        return store
    if state == "restart_required":
        move(state)
        return store
    store.record_application_intent(config_id="cfg", operation_id="original", delegate="shiva")
    if state == "applying":
        return store
    if state == "application_outcome_unknown":
        store.application_outcome_unknown(config_id="cfg", operation_id="unknown-audit")
        return store
    outcome = "rejected" if state == "application_failed" else "applied"
    receipt = issue(store, outcome)
    if outcome == "rejected":
        store.application_failed(
            config_id="cfg",
            operation_id="failure-audit",
            delegate="shiva",
            reason="fixture rejection",
            delegate_confirmation=receipt,
        )
        return store
    store.application_confirmed(
        config_id="cfg",
        operation_id="completion-audit",
        delegate="shiva",
        applied_version=1,
        confirmation=receipt,
    )
    if state == "applied":
        return store
    if state == "superseded":
        store.transition(
            "cfg",
            to_state="superseded",
            operation_id="supersede",
            reason="fixture",
            desired_version=2,
            payload=payload().model_copy(update={"alias": "successor"}),
        )
        return store
    store.rollback_pending(config_id="cfg", operation_id="rollback")
    if state == "rollback_pending":
        return store
    evidence = store._approval_authority.issue_evidence(
        config_id="cfg",
        version=2,
        payload_digest=store._digest(payload()),
        account_key="account",
        module="shiva",
        operation_id="rollback-complete",
    )
    store.rollback_completed(
        config_id="cfg", operation_id="rollback-complete", approval_evidence=evidence
    )
    assert store.get("cfg").state == "rolled_back"
    return store


def issue(store, outcome="applied", operation="original"):
    store._application_delegate.set_outcome(operation_id=operation, outcome=outcome)
    rec = store.get("cfg")
    return store._application_delegate.apply(
        config_id="cfg",
        version=rec.desired_version,
        payload_digest=store._digest(rec.payload),
        delegate="shiva",
        operation_id=operation,
    )


@pytest.mark.parametrize("state", list(LEGAL_TRANSITIONS))
@pytest.mark.parametrize(
    "attack", ["future-applied", "failure", "rollback", "future-version", "approval-policy"]
)
def test_every_state_rejects_unverified_sensitive_mutation(tmp_path, state, attack):
    store = at_state(tmp_path, state)
    before = store.get("cfg")
    params = {
        "to_state": next(iter(LEGAL_TRANSITIONS[state])),
        "operation_id": "attack",
        "reason": "fixture",
    }
    if attack == "future-applied":
        params.update(to_state="rolled_back", applied_version=99)
    elif attack == "failure":
        params.update(to_state="application_failed")
    elif attack == "rollback":
        params.update(to_state="rolled_back")
    elif attack == "future-version":
        params.update(desired_version=99)
    else:
        params.update(requires_approval=True)
    with pytest.raises(ValueError):
        store.transition("cfg", **params)
    assert store.get("cfg") == before
    assert store.get_operation("attack") is None
    store.close()


@pytest.mark.parametrize("state", ["applying", "application_outcome_unknown"])
@pytest.mark.parametrize("entry", ["generic", "helper", "reconcile"])
@pytest.mark.parametrize("outcome", ["applied", "rejected", "not_applied"])
def test_exact_original_outcomes_across_all_completion_entries(tmp_path, state, entry, outcome):
    store = at_state(tmp_path, state)
    receipt = issue(store, outcome)
    if entry == "generic":
        result = store.transition(
            "cfg",
            to_state="applied" if outcome == "applied" else "application_failed",
            operation_id="event",
            reason="verified",
            application_confirmation=receipt,
            applied_version=1 if outcome == "applied" else None,
        )
    elif entry == "reconcile":
        result = store.reconcile_application(
            config_id="cfg", operation_id="event", confirmation=receipt
        )
    elif outcome == "applied":
        result = store.application_confirmed(
            config_id="cfg",
            operation_id="event",
            confirmation=receipt,
            delegate="shiva",
            applied_version=1,
        )
    else:
        result = store.application_failed(
            config_id="cfg",
            operation_id="event",
            delegate_confirmation=receipt,
            delegate="shiva",
            reason="verified",
        )
    assert result.application_intent.operation_id == "original"
    assert result.operation_id == "event"
    assert not result.reconciliation_required
    assert result.state == ("applied" if outcome == "applied" else "application_failed")
    if outcome != "applied":
        result = store.apply_configuration(
            config_id="cfg", operation_id="safe-retry", delegate="shiva", applied_version=1
        )
        assert result.state == "applied"
    store.close()


@pytest.mark.parametrize(
    "entry",
    [
        "application_failed",
        "conflict",
        "restart_required",
        "apply_started",
        "rollback_pending",
        "validate",
        "reject",
    ],
)
def test_direct_lifecycle_helpers_cannot_release_unknown(tmp_path, entry):
    store = at_state(tmp_path, "application_outcome_unknown")
    rec = store.get("cfg")
    with pytest.raises(ValueError):
        getattr(store.lifecycle, entry)(rec, operation_id="attack")
    assert store.get("cfg") == rec


@pytest.mark.parametrize("outcome", ["applied", "rejected", "not_applied"])
def test_restart_uses_immutable_original_intent(tmp_path, outcome):
    store = at_state(tmp_path, "applying")
    delegate = store._application_delegate
    store.application_outcome_unknown(config_id="cfg", operation_id="different-audit-event")
    store.close()
    restarted = ConfigurationStore(
        database_path=str(tmp_path / "config.sqlite"), application_delegate=delegate
    )
    assert restarted.get("cfg").application_intent.operation_id == "original"
    result = restarted.reconcile_application(
        config_id="cfg", operation_id="recovery-event", confirmation=issue(restarted, outcome)
    )
    assert result.application_intent.operation_id == "original"
    assert result.state == ("applied" if outcome == "applied" else "application_failed")


@pytest.mark.parametrize("outcome", ["rejected", "not_applied"])
def test_negative_evidence_cannot_mark_applied(tmp_path, outcome):
    store = at_state(tmp_path, "applying")
    with pytest.raises(ValueError):
        store.application_confirmed(
            config_id="cfg",
            operation_id="event",
            delegate="shiva",
            applied_version=1,
            confirmation=issue(store, outcome),
        )
    assert store.get("cfg").state == "applying"


def test_approved_policy_cannot_be_downgraded(tmp_path):
    store = ConfigurationStore(database_path=str(tmp_path / "requires.sqlite"))
    store.create_draft(
        config_id="cfg",
        account_key="account",
        module="shiva",
        payload=payload(),
        operation_id="draft",
        requires_approval=True,
    )
    store.transition("cfg", to_state="validated", operation_id="valid", reason="fixture")
    with pytest.raises(ValueError):
        store.transition(
            "cfg",
            to_state="approved",
            operation_id="bypass",
            reason="fixture",
            requires_approval=False,
        )


def test_trusted_issuer_is_bound_to_original_intent(tmp_path):
    store = at_state(tmp_path, "applying")
    store._application_delegate = SyntheticApplicationDelegate(delegate_id="shiva")
    with pytest.raises(ValueError):
        store.reconcile_application(
            config_id="cfg", operation_id="event", confirmation=issue(store)
        )


@pytest.mark.parametrize("attack", ["stale", "future", "revoked", "altered"])
def test_application_evidence_freshness_and_revocation(tmp_path, monkeypatch, attack):
    import trishul.contracts.config_management as contracts

    store = at_state(tmp_path, "applying")
    now = datetime.now(UTC)
    if attack in {"stale", "future"}:

        class IssuanceClock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now + timedelta(seconds=-301 if attack == "stale" else 301)

        with monkeypatch.context() as scoped:
            scoped.setattr(contracts, "datetime", IssuanceClock)
            receipt = issue(store)
    else:
        receipt = issue(store)
    if attack == "revoked":
        store._application_delegate.revoke(confirmation_id=receipt.confirmation_id)
    if attack == "altered":
        receipt = receipt.model_copy(update={"outcome": "rejected"})
    with pytest.raises(ValueError):
        store.reconcile_application(config_id="cfg", operation_id="event", confirmation=receipt)
    assert store.get("cfg").state == "applying"


def test_competing_application_writers_invoke_delegate_once(tmp_path):
    first = at_state(tmp_path, "approved")
    second = ConfigurationStore(
        database_path=str(tmp_path / "config.sqlite"),
        application_delegate=first._application_delegate,
    )
    barrier = Barrier(2)

    def apply(store, operation):
        barrier.wait()
        try:
            return store.apply_configuration(
                config_id="cfg", operation_id=operation, delegate="shiva", applied_version=1
            ).state
        except ValueError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(apply, store, f"writer-{i}") for i, store in enumerate((first, second))]
        outcomes = [j.result() for j in jobs]
    assert outcomes.count("applied") == 1
    assert outcomes.count("conflict") == 1
    assert len(first._application_delegate._confirmations) == 1
    assert first._conn.execute("SELECT COUNT(*) FROM config_application_intents").fetchone()[0] == 1


def test_failed_intent_transaction_has_no_external_effect(tmp_path):
    store = at_state(tmp_path, "approved")
    store._conn.execute(
        "CREATE TRIGGER fail_intent BEFORE INSERT ON config_application_intents BEGIN SELECT RAISE(ABORT, 'fixture'); END"
    )
    before = store.get("cfg")
    with pytest.raises(sqlite3.IntegrityError):
        store.apply_configuration(
            config_id="cfg", operation_id="original", delegate="shiva", applied_version=1
        )
    assert store.get("cfg") == before
    assert store.get_operation("original") is None
    assert not store._application_delegate._confirmations


def test_idempotent_completed_application_never_reinvokes_delegate(tmp_path):
    store = at_state(tmp_path, "applied")
    before = store.get("cfg")
    assert (
        store.apply_configuration(
            config_id="cfg", operation_id="original", delegate="shiva", applied_version=1
        )
        == before
    )
    assert len(store._application_delegate._confirmations) == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("account_number", "other"),
        ("broker", "other"),
        ("server", "other"),
        ("execution_enabled", True),
    ],
)
def test_identity_and_investor_restrictions_on_new_versions(tmp_path, field, value):
    store = at_state(tmp_path, "applied")
    changes = {field: value}
    if field == "execution_enabled":
        changes["investor_read_only"] = True
    with pytest.raises(ValueError):
        store.transition(
            "cfg",
            to_state="superseded",
            operation_id="edit",
            reason="fixture",
            desired_version=2,
            payload=payload().model_copy(update=changes),
        )


def test_direct_lifecycle_rejects_foreign_approval():
    from trishul.contracts.config_management import SyntheticApprovalAuthority

    lifecycle = ConfigurationLifecycle(actor="fixture")
    rec = lifecycle.create_draft(
        config_id="cfg",
        account_key="account",
        module="shiva",
        payload=payload(),
        operation_id="draft",
        requires_approval=True,
    )
    rec = lifecycle.validate(rec, operation_id="validated")
    rec = lifecycle.request_approval(rec, operation_id="requested")
    evidence = SyntheticApprovalAuthority(authority_id="fixture").issue_evidence(
        config_id="cfg",
        version=1,
        payload_digest=lifecycle._digest(rec.payload),
        account_key="account",
        module="shiva",
        operation_id="approve",
    )
    with pytest.raises(ValueError):
        lifecycle.approve(rec, operation_id="approve", approval_evidence=evidence)


def test_revoked_approval_blocks_external_application(tmp_path):
    store = ConfigurationStore(database_path=str(tmp_path / "requires.sqlite"))
    store.create_draft(
        config_id="cfg",
        account_key="account",
        module="shiva",
        payload=payload(),
        operation_id="draft",
        requires_approval=True,
    )
    store.transition("cfg", to_state="validated", operation_id="validate", reason="fixture")
    proof = store._approval_authority.issue_evidence(
        config_id="cfg",
        version=1,
        payload_digest=store._digest(payload()),
        account_key="account",
        module="shiva",
        operation_id="approve",
    )
    store.transition(
        "cfg",
        to_state="approved",
        operation_id="approve",
        reason="fixture",
        approval_evidence=proof,
    )
    store._approval_authority.revoke(evidence_id=proof.evidence_id)
    with pytest.raises(ValueError):
        store.apply_configuration(
            config_id="cfg", operation_id="apply", delegate="shiva", applied_version=1
        )
    assert store.get("cfg").state == "approved"
    assert not store._application_delegate._confirmations


def test_superseding_version_requires_its_own_validation_and_approval(tmp_path):
    store = at_state(tmp_path, "superseded")
    with pytest.raises(ValueError):
        store.apply_configuration(
            config_id="cfg", operation_id="shortcut", delegate="shiva", applied_version=2
        )
    store.transition("cfg", to_state="validated", operation_id="validate-v2", reason="fixture")
    store.transition("cfg", to_state="approved", operation_id="approve-v2", reason="fixture")
    result = store.apply_configuration(
        config_id="cfg", operation_id="apply-v2", delegate="shiva", applied_version=2
    )
    assert result.applied_version == result.desired_version == 2
    assert result.payload.alias == "successor"


def test_rollback_unknown_keeps_previous_applied_version_until_exact_reconciliation(tmp_path):
    store = at_state(tmp_path, "rollback_pending")
    store._application_delegate.set_outcome(
        operation_id="rollback-finish-application", outcome="unknown"
    )
    proof = store._approval_authority.issue_evidence(
        config_id="cfg",
        version=2,
        payload_digest=store._digest(payload()),
        account_key="account",
        module="shiva",
        operation_id="rollback-finish",
    )
    result = store.rollback_completed(
        config_id="cfg", operation_id="rollback-finish", approval_evidence=proof
    )
    assert result.state == "application_outcome_unknown"
    assert result.applied_version == 1
    assert result.desired_version == 2
    receipt = issue(store, operation="rollback-finish-application")
    result = store.reconcile_application(
        config_id="cfg", operation_id="rollback-reconciled", confirmation=receipt
    )
    assert result.state == "rolled_back"
    assert result.applied_version == 2


def test_pure_rollback_reducer_never_invokes_external_delegate(tmp_path, monkeypatch):
    store = at_state(tmp_path, "rollback_pending")
    proof = store._approval_authority.issue_evidence(
        config_id="cfg",
        version=2,
        payload_digest=store._digest(payload()),
        account_key="account",
        module="shiva",
        operation_id="rollback-finish",
    )

    def forbidden(**kwargs):
        pytest.fail("a pure reducer invoked an external effect before a durable intent commit")

    monkeypatch.setattr(store._application_delegate, "apply", forbidden)
    prepared = store.lifecycle.rollback_completed(
        store.get("cfg"), operation_id="rollback-finish", approval_evidence=proof
    )
    assert prepared.state == "approved"
    assert prepared.desired_version == 2
    assert prepared.applied_version == 1
    assert store.get("cfg").state == "rollback_pending"


@pytest.mark.parametrize("kind", ["credential", "execution-enabled"])
def test_rollback_refuses_unproved_credential_validity_and_permissions(kind):
    from trishul.contracts.config_management import CredentialConfigPayload
    from trishul.contracts.credential import new_credential_ref

    lifecycle = ConfigurationLifecycle(actor="fixture")
    risky = (
        CredentialConfigPayload(
            credref=new_credential_ref(),
            purpose="trading_password",
            provider="synthetic",
            account_key="account",
        )
        if kind == "credential"
        else payload().model_copy(update={"execution_enabled": True})
    )
    record = lifecycle.create_draft(
        config_id="cfg", account_key="account", module="shiva", payload=risky, operation_id="draft"
    ).model_copy(update={"state": "rollback_pending"})
    proof = lifecycle._approval_authority.issue_evidence(
        config_id="cfg",
        version=2,
        payload_digest=lifecycle._digest(risky),
        account_key="account",
        module="shiva",
        operation_id="rollback",
    )
    with pytest.raises(ValueError, match="cannot be established"):
        lifecycle.rollback_completed(record, operation_id="rollback", approval_evidence=proof)
