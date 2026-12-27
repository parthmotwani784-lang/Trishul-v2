"""Behavioral tests for the canonical credential reference contract.

Covers valid and invalid references, reference opacity, parsing/serialization
equality, and validation behavior.  The reference carries no account, broker,
provider, purpose or secret material.
"""

from __future__ import annotations

import pytest

from trishul.contracts.credential import (
    CredentialPurpose,
    format_credential_ref,
    new_credential_ref,
    parse_credential_ref,
)


def test_valid_credential_reference_format() -> None:
    ref = new_credential_ref(credential_version=1)
    assert ref.startswith("credref://v1/")
    assert ref.endswith("@v1")
    credential_id, version = parse_credential_ref(ref)
    assert format_credential_ref(credential_id, version) == ref


def test_credential_reference_is_opaque_no_embedded_sensitive_data() -> None:
    ref = new_credential_ref(credential_version=3)
    # The reference must not contain account numbers, broker names, passwords,
    # usernames, purposes or other sensitive details.
    for token in ("account", "broker", "password", "secret", "trading", "investor", "api_key"):
        assert token not in ref.lower()
    credential_id, version = parse_credential_ref(ref)
    assert version == 3
    assert len(credential_id) == 36  # standard UUID with dashes


def test_credential_reference_equality() -> None:
    ref1 = new_credential_ref(credential_version=1)
    ref2 = new_credential_ref(credential_version=1)
    assert ref1 != ref2  # random identifiers differ
    cid1, v1 = parse_credential_ref(ref1)
    assert format_credential_ref(cid1, v1) == ref1


def test_invalid_reference_format_version() -> None:
    with pytest.raises(ValueError, match="Invalid credential reference format"):
        parse_credential_ref("credref://v2/00000000-0000-0000-0000-000000000000@v1")


def test_invalid_reference_uuid() -> None:
    with pytest.raises(ValueError, match="Invalid credential reference format"):
        parse_credential_ref("credref://v1/not-a-uuid@v1")


def test_invalid_reference_credential_version() -> None:
    with pytest.raises(ValueError, match="Credential version must be at least 1"):
        parse_credential_ref("credref://v1/00000000-0000-0000-0000-000000000000@v0")
    with pytest.raises(ValueError, match="Invalid credential reference format"):
        parse_credential_ref("credref://v1/00000000-0000-0000-0000-000000000000@abc")


def test_invalid_reference_missing_parts() -> None:
    with pytest.raises(ValueError, match="Invalid credential reference format"):
        parse_credential_ref("credref://v1/00000000-0000-0000-0000-000000000000")
    with pytest.raises(ValueError, match="Invalid credential reference format"):
        parse_credential_ref("00000000-0000-0000-0000-000000000000@v1")
    with pytest.raises(ValueError, match="Invalid credential reference format"):
        parse_credential_ref("")


def test_credential_ref_is_annotated_string() -> None:
    ref = new_credential_ref(credential_version=1)
    assert isinstance(ref, str)


def test_credential_purpose_values() -> None:
    assert "trading_password" in CredentialPurpose.__args__  # type: ignore[attr-defined]
    assert "investor_password" in CredentialPurpose.__args__  # type: ignore[attr-defined]
    assert "api_key" in CredentialPurpose.__args__  # type: ignore[attr-defined]
    assert "api_secret" in CredentialPurpose.__args__  # type: ignore[attr-defined]
    assert "access_token" in CredentialPurpose.__args__  # type: ignore[attr-defined]
    assert "certificate" in CredentialPurpose.__args__  # type: ignore[attr-defined]


def test_credential_format_version_distinct_from_credential_version() -> None:
    # Format version is fixed at v1 in the URI; credential version can vary.
    ref_v1 = new_credential_ref(credential_version=1)
    ref_v5 = new_credential_ref(credential_version=5)
    _, v1 = parse_credential_ref(ref_v1)
    _, v5 = parse_credential_ref(ref_v5)
    assert v1 == 1
    assert v5 == 5
    assert "v1" in ref_v1  # format version
    assert "@v5" in ref_v5  # credential version
