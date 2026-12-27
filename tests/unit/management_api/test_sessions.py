import hashlib

import pytest

from trishul.management_api.errors import Denied
from trishul.management_api.principals import Principal
from trishul.management_api.sessions import LoginRecord, Sessions


def test_login_reauth_grant_changes_and_idle_expiry() -> None:
    secret = "A" * 43
    now = 0.0
    principal = Principal("fixture", 1, ())
    records = {"fixture": LoginRecord(principal, hashlib.sha256(secret.encode()).digest())}
    sessions = Sessions(records, lambda: now)
    key, proof = sessions.bootstrap()
    with pytest.raises(Denied, match="csrf"):
        sessions.login(key, "invalid", "fixture", secret)
    token, session = sessions.login(key, proof, "fixture", secret)
    with pytest.raises(Denied, match="csrf"):
        sessions.login(key, proof, "fixture", secret)
    replacement, renewed = sessions.reauthenticate(token, session.csrf, secret)
    assert renewed.csrf != session.csrf
    with pytest.raises(Denied, match="authentication_required"):
        sessions.require(token)
    now = 600
    with pytest.raises(Denied, match="authentication_required"):
        sessions.require(replacement)
    key, proof = sessions.bootstrap()
    token, _ = sessions.login(key, proof, "fixture", secret)
    records.clear()
    with pytest.raises(Denied, match="authentication_required"):
        sessions.require(token)
