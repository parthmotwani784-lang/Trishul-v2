"""Credential resolution for notification delivery providers.

Credential *references* (never plaintext secrets) are stored in configuration.
A resolver maps a reference to the actual secret at delivery time. The
resolved secret is held in memory only and is never written to logs, errors,
metrics, reports, status projections, or configuration reads.

This module intentionally depends only on the standard library so no new
runtime dependency is introduced.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class CredentialResolver(Protocol):
    """Resolve a credential reference to its secret value.

    Implementations are supplied by the operational environment (for example
    a future shared credential service backed by Dashboard Management). This
    package ships a synthetic, in-memory resolver for offline qualification.
    """

    def resolve(self, reference: str) -> str:
        """Return the secret bound to ``reference``.

        Args:
            reference: Credential reference from provider configuration.

        Returns:
            The resolved secret value.

        Raises:
            CredentialUnavailableError: If the reference is unknown or unavailable.
            ValueError: If the reference is malformed.
        """
        ...


class SyntheticCredentialResolver:
    """Test-only in-memory credential resolver.

    Backed by a synthetic mapping. Never used with real credentials and never
    persisted to disk. Intended for offline qualification until the shared
    credential service is qualified.
    """

    def __init__(self, secrets: dict[str, str] | None = None) -> None:
        self._secrets: dict[str, str] = dict(secrets or {})

    def resolve(self, reference: str) -> str:
        if not reference or not reference.strip():
            raise ValueError("credential reference must not be empty")
        if reference not in self._secrets:
            raise CredentialUnavailableError(f"unavailable credential reference: {reference!r}")
        return self._secrets[reference]

    def set(self, reference: str, secret: str) -> None:
        """Bind a synthetic secret to a reference (test/dis-fixturing only)."""
        self._secrets[reference] = secret

    def references(self) -> list[str]:
        return sorted(self._secrets)

    def worker_snapshot(self, references: tuple[str, ...]) -> SyntheticCredentialResolver:
        """Bounded, call-local synthetic fixture transfer; never a live-store API."""
        selected = {key: self._secrets[key] for key in references if key in self._secrets}
        if (len(references) > 3 or any(type(key) is not str or len(key) > 256 for key in references)
            or any(type(value) is not str or len(value) > 8192 for value in selected.values())):
            raise ValueError("synthetic resolver payload exceeds worker limit")
        return SyntheticCredentialResolver(selected)


class CredentialUnavailableError(RuntimeError):
    """A configured credential reference could not be resolved."""
