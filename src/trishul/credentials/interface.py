"""Provider-independent credential service interface.

Defines the canonical credential lifecycle protocol and outcome types.
Implementations are provider-specific (Windows Credential Manager,
Linux Secret Service, synthetic test provider).  The synthetic provider is
never an automatic operational fallback.
"""

from __future__ import annotations

from typing import Literal, Protocol, runtime_checkable

from trishul.contracts.credential import (
    CredentialAuthorizationContext,
    CredentialEntry,
    CredentialMetadata,
    CredentialProvider,
    CredentialPurpose,
    CredentialRef,
    CredentialResolutionResult,
    CredentialVersion,
    RotationHandoverEvidence,
)

# ---------------------------------------------------------------------------
# Service outcomes
# ---------------------------------------------------------------------------

CredentialOutcome = Literal[
    "success",
    "unavailable",
    "locked",
    "unsupported",
    "uncertain",
    "not_found",
    "conflict",
    "rejected",
]


class CredentialWriteResult:
    """Outcome of a write/replace/rotate/revoke operation."""

    def __init__(
        self,
        outcome: CredentialOutcome,
        *,
        ref: CredentialRef | None = None,
        version: CredentialVersion | None = None,
        operation_id: str | None = None,
        reason: str | None = None,
    ) -> None:
        self.outcome = outcome
        self.ref = ref
        self.version = version
        self.operation_id = operation_id
        self.reason = reason

    @property
    def is_success(self) -> bool:
        return self.outcome == "success"

    @property
    def is_uncertain(self) -> bool:
        return self.outcome == "uncertain"

    @property
    def is_rejected(self) -> bool:
        return self.outcome == "rejected"

    def __repr__(self) -> str:
        return (
            f"CredentialWriteResult(outcome={self.outcome!r}, "
            f"ref={self.ref!r}, version={self.version!r}, "
            f"operation_id={self.operation_id!r}, reason={self.reason!r})"
        )


class CredentialReadResult:
    """Outcome of a metadata read (redacted; never returns the secret)."""

    def __init__(
        self,
        outcome: CredentialOutcome,
        *,
        metadata: CredentialMetadata | None = None,
        entry: CredentialEntry | None = None,
        reason: str | None = None,
    ) -> None:
        self.outcome = outcome
        self.metadata = metadata
        self.entry = entry
        self.reason = reason

    @property
    def is_success(self) -> bool:
        return self.outcome == "success"

    @property
    def is_uncertain(self) -> bool:
        return self.outcome == "uncertain"

    def __repr__(self) -> str:
        return (
            f"CredentialReadResult(outcome={self.outcome!r}, "
            f"metadata={self.metadata!r}, reason={self.reason!r})"
        )


class CredentialResolutionOutcome:
    """Outcome of an authorized internal secret resolution.

    The resolved secret exists transiently in authorized process memory only.
    This result must never be serialized to browser storage, logs, responses
    or audit records.
    """

    def __init__(
        self,
        outcome: CredentialOutcome,
        *,
        resolution: CredentialResolutionResult | None = None,
        reason: str | None = None,
    ) -> None:
        self.outcome = outcome
        self.resolution = resolution
        self.reason = reason

    @property
    def is_success(self) -> bool:
        return self.outcome == "success"

    @property
    def is_uncertain(self) -> bool:
        return self.outcome == "uncertain"

    def __repr__(self) -> str:
        return (
            f"CredentialResolutionOutcome(outcome={self.outcome!r}, "
            f"resolution={self.resolution!r}, reason={self.reason!r})"
        )


# ---------------------------------------------------------------------------
# Credential service protocol
# ---------------------------------------------------------------------------


@runtime_checkable
class CredentialService(Protocol):
    """Shared credential lifecycle service.

    All modules (SHIVA, BRAHMA, Notifications, etc.) consume this interface
    without importing the dashboard frontend or management HTTP service.
    """

    def write_credential(
        self,
        *,
        purpose: CredentialPurpose,
        provider: CredentialProvider,
        account_key: str,
        secret: str,
        authorization_context: CredentialAuthorizationContext,
        version: CredentialVersion = 1,
    ) -> CredentialWriteResult:
        """Write-only credential entry.  The secret is never returned.

        Creates a new credential reference and stores the secret in the
        configured OS credential provider.  Returns a redacted reference
        and metadata; the secret is not included in the result.
        """
        ...

    def read_metadata(
        self,
        *,
        ref: CredentialRef,
        account_key: str,
    ) -> CredentialReadResult:
        """Return redacted metadata for a reference.  Never returns the secret."""
        ...

    def resolve_secret(
        self,
        *,
        ref: CredentialRef,
        account_key: str,
        purpose: CredentialPurpose,
        authorization_context: CredentialAuthorizationContext,
    ) -> CredentialResolutionOutcome:
        """Authorized internal secret resolution.

        Requires a trusted authorization context.  Possession of a reference
        alone is insufficient.  Investor credentials must not be authorized
        for execution operations.
        """
        ...

    def replace_credential(
        self,
        *,
        ref: CredentialRef,
        account_key: str,
        new_secret: str,
        authorization_context: CredentialAuthorizationContext,
    ) -> CredentialWriteResult:
        """Replace a credential secret, staging a new version."""
        ...

    def rotate_credential(
        self,
        *,
        ref: CredentialRef,
        account_key: str,
        new_secret: str,
        authorization_context: CredentialAuthorizationContext,
    ) -> CredentialWriteResult:
        """Rotate a credential: stage replacement, validate, handover,
        confirm protection, retire old version.

        Returns the new credential reference and version.  The old version
        is retained until safe handover is confirmed.
        """
        ...

    def revoke_credential(
        self,
        *,
        ref: CredentialRef,
        account_key: str,
        authorization_context: CredentialAuthorizationContext,
    ) -> CredentialWriteResult:
        """Revoke a credential reference.

        Rejected if it is the only usable credential needed to manage
        existing exposure or if unresolved protective obligations depend on it.
        """
        ...

    def confirm_rotation(
        self,
        *,
        operation_id: str,
        account_key: str,
        authorization_context: CredentialAuthorizationContext,
        handover_evidence: RotationHandoverEvidence,
    ) -> CredentialWriteResult:
        """Retire the original only after genuine, positively safe handover."""
        ...

    def verify_credential(
        self,
        *,
        ref: CredentialRef,
        account_key: str,
        purpose: CredentialPurpose,
        authorization_context: CredentialAuthorizationContext,
    ) -> CredentialWriteResult:
        """Connection verification without returning the secret value.

        Verification is not authorization to trade.
        """
        ...

    def reconcile_interrupted_rotation(
        self,
        *,
        operation_id: str,
        account_key: str,
    ) -> CredentialWriteResult:
        """Reconcile an interrupted credential rotation after restart.

        Inspects durable operation metadata and either completes, rolls
        forward, or safely retains the unresolved state.
        """
        ...


__all__ = [
    "CredentialOutcome",
    "CredentialReadResult",
    "CredentialResolutionOutcome",
    "CredentialService",
    "CredentialWriteResult",
]
