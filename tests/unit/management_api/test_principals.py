"""Authorization must not combine separate grants into wider authority."""

from trishul.management_api.principals import Grant, Principal


def test_account_module_purpose_and_scope_must_share_a_grant() -> None:
    principal = Principal(
        "fixture",
        1,
        (
            Grant("account-a", "module-a", "trading_password", frozenset({"read"})),
            Grant("account-a", "module-b", "investor_password", frozenset({"write"})),
            Grant("account-b", "module-a", "trading_password", frozenset({"write"})),
        ),
    )
    assert principal.permits(
        account="account-a", module="module-a", purpose="trading_password", scope="read"
    )
    assert not principal.permits(
        account="account-a", module="module-a", purpose="trading_password", scope="write"
    )
    assert not principal.permits(
        account="account-a", module="module-b", purpose="trading_password", scope="write"
    )
    assert not principal.permits(
        account="account-c", module="module-a", purpose="trading_password", scope="read"
    )
