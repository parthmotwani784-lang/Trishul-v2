"""DM-T01--T06: public boundary regressions; run unchanged before and after."""

from datetime import UTC, datetime

import pytest

from trishul.configuration.store import ConfigurationStore
from trishul.contracts.config_management import AccountConfigPayload, ApplicationConfirmation


def approved(tmp_path):
    store = ConfigurationStore(database_path=str(tmp_path / "config.sqlite"))
    store.create_draft(
        config_id="config",
        account_key="account",
        module="shiva",
        operation_id="draft",
        payload=AccountConfigPayload(
            alias="alias",
            account_number="synthetic",
            broker="fixture",
            platform="fixture",
            server="fixture",
            environment="demo",
            account_type="personal",
            currency="USD",
        ),
    )
    store.transition("config", to_state="validated", operation_id="validate", reason="fixture")
    store.transition("config", to_state="approved", operation_id="approve", reason="fixture")
    return store


def applying(tmp_path):
    store = approved(tmp_path)
    store.record_application_intent(config_id="config", operation_id="original", delegate="shiva")
    return store


def confirmation(store, operation="foreign"):
    record = store.get("config")
    return store._application_delegate.apply(
        config_id="config",
        version=1,
        payload_digest=store._digest(record.payload),
        delegate="shiva",
        operation_id=operation,
    )


def test_dm_t01_completion_cannot_use_foreign_operation(tmp_path):
    store = applying(tmp_path)
    store.application_outcome_unknown(config_id="config", operation_id="original")
    with pytest.raises(ValueError):
        store.application_confirmed(
            config_id="config",
            operation_id="foreign",
            applied_version=1,
            delegate="shiva",
            confirmation=confirmation(store),
        )
    assert store.get("config").state == "application_outcome_unknown"


def test_dm_t02_boolean_cannot_override_unknown(tmp_path):
    store = applying(tmp_path)
    store.application_outcome_unknown(config_id="config", operation_id="original")
    with pytest.raises(ValueError):
        store.transition(
            "config",
            to_state="applying",
            operation_id="foreign",
            reason="bypass",
            allow_from_unknown=True,
        )
    assert store.get("config").state == "application_outcome_unknown"


def test_dm_t03_generic_failure_requires_evidence(tmp_path):
    store = applying(tmp_path)
    with pytest.raises(ValueError):
        store.transition(
            "config",
            to_state="application_failed",
            operation_id="failure",
            reason="unverified timeout",
        )
    assert store.get("config").state == "applying"
    with pytest.raises(ValueError):
        store.apply_configuration(
            config_id="config", operation_id="retry", delegate="shiva", applied_version=1
        )


def test_dm_t04_fabricated_rejection_rejected(tmp_path):
    store = applying(tmp_path)
    fake = ApplicationConfirmation(
        confirmation_id="fake",
        config_id="foreign",
        version=9,
        payload_digest="a" * 64,
        delegate="foreign",
        operation_id="foreign",
        outcome="rejected",
        issued_at=datetime.now(UTC),
        authority="foreign",
    )
    with pytest.raises(ValueError):
        store.application_failed(
            config_id="config",
            operation_id="failure",
            reason="fake",
            delegate="foreign",
            delegate_confirmation=fake,
        )
    assert store.get("config").state == "applying"


def test_dm_t05_audit_event_cannot_replace_original_intent(tmp_path):
    store = applying(tmp_path)
    store.application_outcome_unknown(config_id="config", operation_id="foreign")
    with pytest.raises(ValueError):
        store.reconcile_application(
            config_id="config", operation_id="reconcile", confirmation=confirmation(store)
        )
    assert store.get("config").state == "application_outcome_unknown"


def test_dm_t06_generic_rollback_cannot_fabricate_applied_version(tmp_path):
    store = approved(tmp_path)
    store.apply_configuration(
        config_id="config", operation_id="original", delegate="shiva", applied_version=1
    )
    store.rollback_pending(config_id="config", operation_id="rollback")
    with pytest.raises(ValueError):
        store.transition(
            "config",
            to_state="rolled_back",
            operation_id="finish",
            reason="bypass",
            applied_version=99,
        )
    assert store.get("config").applied_version == 1
