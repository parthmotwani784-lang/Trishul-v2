"""Explicit management grants; identifiers alone never grant authority."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Grant:
    account: str
    module: str
    purpose: str
    scopes: frozenset[str]


@dataclass(frozen=True, slots=True)
class Principal:
    identifier: str
    epoch: int
    grants: tuple[Grant, ...]

    def permits(self, *, account: str, module: str, purpose: str, scope: str) -> bool:
        """Require all dimensions in the same explicit grant."""
        return any(
            grant.account == account
            and grant.module == module
            and grant.purpose == purpose
            and scope in grant.scopes
            for grant in self.grants
        )
