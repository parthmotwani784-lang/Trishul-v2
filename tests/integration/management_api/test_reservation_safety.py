from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
from uuid import uuid4

import pytest

from trishul.contracts.credential import (
    CredentialOperationCapability,
    format_credential_ref,
    parse_credential_ref,
)
from trishul.credentials.correlation import CredentialCorrelation, CredentialReservation
from trishul.credentials.persistence import SQLiteCredentialMetadataStore
from trishul.credentials.providers import SyntheticCredentialProvider
from trishul.credentials.synthetic import SyntheticAuthorizationVerifier, SyntheticCredentialService

PURPOSE = "trading_password"


@pytest.fixture
def credential_service(tmp_path):
    with closing(SQLiteCredentialMetadataStore(database_path=str(tmp_path / "metadata.db"))) as db:
        verifier = SyntheticAuthorizationVerifier()
        provider = SyntheticCredentialProvider()
        service = SyntheticCredentialService(
            metadata_store=db, verifier=verifier, provider=provider
        )
        correlation = CredentialCorrelation(tmp_path / "correlation.db", db, verifier, service)

        def context(action, fence):
            return verifier.issue_context(
                module="shiva",
                account_key="a",
                purpose=PURPOSE,
                fencing_token=fence,
                operation=CredentialOperationCapability(
                    module="shiva", operation=f"{action}_{PURPOSE}", is_execution=False
                ),
            )

        yield service, correlation, provider, context


@pytest.mark.parametrize("action", ["replace", "rotate"])
def test_staging_keeps_original_provider_entry_unchanged(credential_service, action):
    _, correlation, provider, context = credential_service
    created = correlation.execute(
        uuid4().hex, context("write", 1), "write", secret="initial fixture"
    )
    assert created.is_success
    initial_id, initial_version = parse_credential_ref(created.ref)
    original_target = f"trishul:a:{initial_id}"
    original_entry = provider.read(target=original_target)
    rotated = correlation.execute(
        uuid4().hex, context(action, 2), action, original=created.ref, secret="replacement fixture"
    )
    assert rotated.is_success
    next_id, next_version = parse_credential_ref(rotated.ref)
    assert next_id != initial_id
    assert next_version == initial_version + 1
    assert provider.read(target=original_target) == original_entry
    assert provider.read(target=f"trishul:a:{next_id}")[0] == "replacement fixture"


def test_effect_entry_rejects_unissued_and_consumed_reservations(credential_service):
    service, correlation, provider, context = credential_service
    authorization = context("write", 1)

    def dispatch(identity):
        return service.write_credential(
            purpose=PURPOSE,
            provider="synthetic",
            account_key="a",
            secret="fixture",
            authorization_context=authorization,
            _reservation=identity,
        )

    with pytest.raises(ValueError, match="no pending credential reservation"):
        dispatch(uuid4().hex)
    assert provider.snapshot() == {}
    identity = uuid4().hex
    assert correlation.execute(identity, authorization, "write", secret="fixture").is_success
    previous = provider.snapshot()
    with pytest.raises(ValueError, match="no pending credential reservation"):
        dispatch(identity)
    assert provider.snapshot() == previous


def test_effect_entry_rejects_different_authorization_context(credential_service, monkeypatch):
    service, correlation, provider, context = credential_service
    authorization = context("write", 1)
    another_context = context("write", 2)
    original = service.write_credential

    def try_other_context(**fields):
        with pytest.raises(ValueError, match="does not match"):
            original(**(fields | {"authorization_context": another_context}))
        assert provider.snapshot() == {}
        return original(**fields)

    monkeypatch.setattr(service, "write_credential", try_other_context)
    assert correlation.execute(uuid4().hex, authorization, "write", secret="fixture").is_success
    assert len(provider.snapshot()) == 1


def test_provider_destination_creation_is_atomic():
    provider = SyntheticCredentialProvider()

    def create(secret):
        return provider.create(target="fixture-destination", secret=secret, attributes={})

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(create, ("fixture-one", "fixture-two"))) == [False, True]
    original = provider.read(target="fixture-destination")
    assert original is not None
    assert not create("third fixture")
    assert provider.read(target="fixture-destination") == original


def reservation(destination, version, action):
    identity = uuid4().hex
    return CredentialReservation(
        identity=identity,
        issuer="shiva",
        account="a",
        purpose=PURPOSE,
        action=action,
        original=None if action == "write" else format_credential_ref(str(uuid4()), version - 1),
        expected_version=None if action == "write" else version - 1,
        destination=format_credential_ref(destination, version),
        domain_id=f"write-{destination}" if action == "write" else f"dm3-{identity}",
        protection_authority=None,
        protection_evidence=None,
    )


@pytest.mark.parametrize(("action", "version"), [("write", 1), ("replace", 2), ("rotate", 12)])
def test_unique_reservation_destination_across_identities_and_versions(
    credential_service, action, version
):
    _, correlation, provider, _ = credential_service
    destination = str(uuid4())
    assert correlation._reserve(reservation(destination, 1, "write"))
    assert not correlation._reserve(reservation(destination, version, action))
    # The final UUID characters are significant.
    other = destination[:-1] + ("0" if destination[-1] != "0" else "1")
    assert correlation._reserve(reservation(other, version, action))
    assert provider.snapshot() == {}


def test_concurrent_reservations_share_one_destination_claim(credential_service):
    _, correlation, provider, _ = credential_service
    destination = str(uuid4())
    barrier = Barrier(2)

    def reserve(binding):
        barrier.wait(timeout=5)
        return correlation._reserve(binding)

    with ThreadPoolExecutor(2) as workers:
        requests = (reservation(destination, 2, "replace"), reservation(destination, 3, "rotate"))
        assert sorted(workers.map(reserve, requests)) == [False, True]
    assert provider.snapshot() == {}
