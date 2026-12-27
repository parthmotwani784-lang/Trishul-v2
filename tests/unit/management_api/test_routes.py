import hashlib
from uuid import uuid4

from trishul.contracts.credential import SyntheticProtectionAuthority
from trishul.management_api.principals import Grant, Principal
from trishul.management_api.routes import Request
from trishul.management_api.service import disposable_routes
from trishul.management_api.sessions import PREAUTH_COOKIE, SESSION_COOKIE, LoginRecord

BASE = "/management/v1/"
SECRET = "A" * 43


def test_offline_configuration_and_credential_commands() -> None:
    config_scopes = frozenset(
        {
            "config:create",
            "config:read",
            "config:validate",
            "config:request_approval",
            "config:approve",
            "config:apply",
            "operations:read",
        }
    )
    credential_scopes = frozenset(
        {
            "credential:write",
            "credential:metadata:read",
            "credential:verify",
            "credential:rotate",
            "credential:handover",
            "operations:read",
        }
    )
    principal = Principal(
        "operator",
        1,
        (
            Grant("a", "shiva", "", config_scopes),
            Grant("a", "shiva", "trading_password", credential_scopes),
        ),
    )
    authority = SyntheticProtectionAuthority()
    positive = False

    def handover(operation):
        return authority.issue_handover_evidence(
            operation_id=operation.operation_id,
            old_ref=operation.ref,
            new_ref=operation.new_ref,
            account_key=operation.account_key,
            new_credential_available=True,
            required_permissions_verified=True,
            consumer_handover_confirmed=positive,
            protective_obligations_preserved=True,
            credential_version_match=True,
            verifier_module="shiva",
        )

    with disposable_routes(
        {
            "operator": LoginRecord(
                principal,
                hashlib.sha256(SECRET.encode()).digest(),
            )
        },
        ("a", "b"),
        protection=authority,
        handover=handover,
    ) as (api, accounts):
        a, b = tuple(accounts)
        boot = api.handle(Request("GET", BASE + "bootstrap", {}, None))
        assert boot.body
        cookie = boot.cookies[0].split(";")[0]
        assert cookie.startswith(PREAUTH_COOKIE)
        login = api.handle(
            Request(
                "POST",
                BASE + "sessions",
                {
                    "cookie": cookie,
                    "x-trishul-csrf": str(boot.body["csrf_token"]),
                },
                {"principal_name": "operator", "login_secret": SECRET},
            )
        )
        assert login.status == 201 and login.body
        cookie = login.cookies[0].split(";")[0]
        assert cookie.startswith(SESSION_COOKIE)
        headers = {"cookie": cookie, "x-trishul-csrf": str(login.body["csrf_token"])}

        def request(path, body=None, *, etag=None, key=None):
            outgoing = headers | {"idempotency-key": key or str(uuid4())}
            if etag is not None:
                outgoing["if-match"] = etag
            return api.handle(
                Request("GET" if body is None else "POST", BASE + path, outgoing, body)
            )

        payload = {
            "type": "account",
            "alias": "fixture",
            "account_number": "sensitive-fixture",
            "broker": "fixture",
            "platform": "mt5",
            "server": "fixture",
            "environment": "demo",
            "account_type": "fixture",
            "currency": "USD",
        }
        draft = {"module": "shiva", "payload": payload}
        assert request(f"accounts/{b}/configurations", draft).status == 404
        assert request(f"accounts/{a}/configurations", draft | {"module": "brahma"}).status == 404
        assert request(f"accounts/{a}/configurations").status == 503
        response = request(f"accounts/{a}/configurations", draft)
        assert response.status == 200 and response.body["result"]["state"] == "draft"
        record = response.body["result"]
        path = f"configurations/{record['handle']}"
        created = response.body["identifier"]
        assert request(f"operations/{created}").status == 200
        assert "sensitive-fixture" not in repr(request(path))
        for action, state in [
            ("validation-requests", "validated"),
            ("approval-requests", "awaiting_approval"),
            ("approvals", "approved"),
            ("application-requests", "applied"),
        ]:
            body = {"desired_version": 1}
            if action == "approvals":
                body["decision"] = "approve"
            if action == "application-requests":
                assert request(path + "/" + action, body, etag='"old"').status == 412
            key = str(uuid4())
            old_etag = record["etag"]
            response = request(path + "/" + action, body, etag=old_etag, key=key)
            assert response.status == 200 and response.body["result"]["state"] == state
            assert request(path + "/" + action, body, etag=old_etag, key=key) == response
            record = response.body["result"]
        secret = "do-not-echo-credential-fixture"
        cred = request(
            f"accounts/{a}/credentials", {"purpose": "trading_password", "secret": secret}
        )
        assert cred.status == 200 and cred.body["result"]["status"] == "success"
        assert secret not in repr(cred)
        handle = cred.body["result"]["handle"]
        metadata = request(f"credentials/{handle}")
        assert secret not in repr(metadata)
        verification = request(
            f"credentials/{handle}/verification-requests", {}, etag=metadata.body["etag"]
        )
        assert verification.status == 200 and verification.body["result"]["status"] == "success"
        staged = request(
            f"credentials/{handle}/rotation-requests",
            {"new_secret": "replacement-fixture"},
            etag=metadata.body["etag"],
        )
        assert staged.status == 200 and staged.body["result"]["status"] == "success"
        rotation = "credential-operations/" + staged.body["result"]["handle"]
        proof = request(rotation)
        negative = request(rotation + "/handover-requests", {}, etag=proof.body["etag"])
        assert negative.body["result"]["status"] == "rejected"
        assert request(f"credentials/{handle}").body["revoked"] is False
        positive = True
        proof = request(rotation)
        confirmed = request(rotation + "/handover-requests", {}, etag=proof.body["etag"])
        assert confirmed.body["result"]["status"] == "success"
        assert request(f"credentials/{handle}").body["revoked"] is True
