"""Canonical opaque credential references and metadata contracts.

Credential references are versioned, opaque identifiers that carry no account,
broker, provider, password or secret material.  Purpose, provider, ownership
and authorization metadata are kept in separate metadata contracts so that
possession of a reference alone never authorizes secret resolution.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from threading import RLock
from typing import Annotated, Literal, Protocol, Self, runtime_checkable

from pydantic import (
    BeforeValidator,
    Field,
    PlainSerializer,
    SecretStr,
    WithJsonSchema,
    field_validator,
    model_validator,
)

from .types import Contract, Fence, Identifier, UtcTime


class ContractError(ValueError):
    """Base error for contract validation failures."""


class CredentialRefError(ContractError):
    """Raised when a credential reference is malformed or cannot be parsed."""


# ---------------------------------------------------------------------------
# Credential reference format version vs credential version
#
# Format version: the schema of the reference URI itself (v1).
# Credential version: the generation of the underlying credential (v1, v2, ...).
# These are deliberately independent so a credential can be rotated without
# changing the reference format, and the format can evolve without rotating
# every credential.
# ---------------------------------------------------------------------------

_CREDENTIAL_REF_FORMAT_VERSION = 1

_REF_PATTERN = re.compile(
    r"^credref://v1/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})@v(\d+)$"
)

CredentialFormatVersion = Literal[1]
CredentialVersion = Annotated[
    int,
    Field(ge=1, le=9223372036854775807),
]


def _new_credential_id() -> str:
    return str(uuid.uuid4())


def _parse_credential_ref(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Credential reference must be a string")
    match = _REF_PATTERN.fullmatch(value.strip())
    if match is None:
        raise ValueError(
            "Invalid credential reference format; expected credref://v1/<uuid>@v<credential-version>"
        )
    return value


def _serialize_credential_ref(value: str) -> str:
    return value


CredentialRef = Annotated[
    str,
    BeforeValidator(_parse_credential_ref),
    PlainSerializer(_serialize_credential_ref, return_type=str, when_used="json"),
    WithJsonSchema(
        {
            "type": "string",
            "pattern": r"^credref://v1/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}@v\d+$",
            "example": "credref://v1/6e0b7f3d4a2c1b9e8f7d6c5b4a3f2e1d@v3",
        }
    ),
]


def parse_credential_ref(ref: CredentialRef) -> tuple[str, int]:
    """Return (credential_id, credential_version) from a parsed reference.

    The credential_id is a random UUID hex string.  It embeds no account,
    broker, provider, purpose or secret material.
    """
    match = _REF_PATTERN.fullmatch(ref)
    if match is None:
        raise ValueError(
            "Invalid credential reference format; expected credref://v1/<uuid>@v<credential-version>"
        )
    credential_id = match.group(1)
    credential_version = int(match.group(2))
    if credential_version < 1:
        raise ValueError("Credential version must be at least 1")
    return credential_id, credential_version


def format_credential_ref(
    credential_id: str, credential_version: CredentialVersion
) -> CredentialRef:
    """Build a canonical credential reference from an opaque id and version."""
    return CredentialRef(f"credref://v1/{credential_id}@v{credential_version}")


def new_credential_ref(*, credential_version: CredentialVersion = 1) -> CredentialRef:
    """Create a fresh credential reference with a random identifier.

    The identifier carries no sensitive or account information.
    """
    return format_credential_ref(_new_credential_id(), credential_version)


# ---------------------------------------------------------------------------
# Credential purpose
# ---------------------------------------------------------------------------

CredentialPurpose = Literal[
    "trading_password",
    "investor_password",
    "api_key",
    "api_secret",
    "access_token",
    "certificate",
]


# ---------------------------------------------------------------------------
# Credential provider
# ---------------------------------------------------------------------------

CredentialProvider = Literal[
    "windows_credential_manager",
    "linux_secret_service",
    "synthetic",
]


# ---------------------------------------------------------------------------
# Credential metadata (separate from the reference; no secret material)
# ---------------------------------------------------------------------------


class CredentialMetadata(Contract):
    """Non-secret metadata for a credential reference.

    Kept separate from CredentialRef so that a reference can be stored in
    ordinary configuration records while metadata (and the secret itself)
    lives in the OS credential store.
    """

    schema_version: Literal[1] = 1
    ref: CredentialRef
    purpose: CredentialPurpose
    provider: CredentialProvider
    account_key: Identifier
    created_at: UtcTime
    rotated_at: UtcTime | None = None
    revoked_at: UtcTime | None = None
    version: CredentialVersion = 1
    authorization_scope: tuple[Identifier, ...] = Field(default_factory=tuple)
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("ref", mode="before")
    @classmethod
    def _coerce_ref(cls, value: object) -> str:
        if isinstance(value, str):
            return value
        return str(value)

    @model_validator(mode="after")
    def _coherent_lifecycle(self) -> Self:
        if self.revoked_at is not None and self.rotated_at is not None:
            if self.revoked_at < self.rotated_at:
                raise ValueError("revoked_at must not precede rotated_at")
        if self.rotated_at is not None and self.rotated_at < self.created_at:
            raise ValueError("rotated_at must not precede created_at")
        if self.version < 1:
            raise ValueError("credential version must be at least 1")
        return self

    @property
    def is_revoked(self) -> bool:
        return self.revoked_at is not None

    @property
    def is_rotated(self) -> bool:
        return self.rotated_at is not None


class CredentialEntry(Contract):
    """The complete stored record: reference plus metadata, never the secret."""

    schema_version: Literal[1] = 1
    ref: CredentialRef
    metadata: CredentialMetadata

    @model_validator(mode="after")
    def _ref_matches_metadata(self) -> Self:
        if self.metadata.ref != self.ref:
            raise ValueError("Credential entry ref does not match metadata ref")
        return self


# ---------------------------------------------------------------------------
# Credential authorization context
# ---------------------------------------------------------------------------


class CredentialAuthorizationContext(Contract):
    """Trusted internal authorization boundary for credential resolution.

    Resolution requires a trusted context issued by an authoritative module.
    Supplying an account ID, purpose string or boolean permission flag alone
    is insufficient.  Investor credentials must not be authorized for
    execution operations.
    """

    schema_version: Literal[1] = 1
    module: Identifier  # e.g. "shiva", "brahma", "notifications"
    operation: CredentialOperationCapability  # exact permitted operation capability
    account_key: Identifier
    purpose: CredentialPurpose
    issued_at: UtcTime
    expires_at: UtcTime
    fencing_token: Fence  # monotonically increasing fencing evidence
    unresolved_protection: bool = False  # True when protective obligations remain unresolved

    @model_validator(mode="after")
    def _coherent_context(self) -> Self:
        if self.expires_at <= self.issued_at:
            raise ValueError("Authorization context must have a positive lifetime")
        if self.purpose == "investor_password" and self.operation.is_execution_operation:
            raise ValueError("Investor credentials must not be authorized for execution operations")
        return self


# ---------------------------------------------------------------------------
# Typed operation capabilities
# ---------------------------------------------------------------------------


class CredentialOperationCapability(Contract):
    """Explicit typed operation capability for credential authorization.

    Replaces substring matching on arbitrary operation name strings with
    typed, validated capabilities.  The consuming module, exact operation,
    and whether the operation is an execution operation are all explicit.
    """

    schema_version: Literal[1] = 1
    module: Identifier  # e.g. "shiva", "brahma", "notifications"
    operation: Identifier  # exact operation within the module
    is_execution: bool = False  # True when the operation performs or enables execution

    @property
    def is_execution_operation(self) -> bool:
        return self.is_execution


# ---------------------------------------------------------------------------
# Rotation handover evidence
# ---------------------------------------------------------------------------


class RotationHandoverEvidence(Contract):
    """Authoritative evidence that a credential rotation handover is safe.

    confirm_rotation must not trust a caller-supplied flag alone.  It
    requires evidence bound to the original operation identity, exact
    credential versions, account identity, required permissions, consumer
    handover confirmation, and preservation of protective obligations.
    """

    schema_version: Literal[1] = 1
    evidence_id: Identifier  # Unique evidence identifier, issued by the verifier
    operation_id: Identifier  # original rotation operation identity
    old_ref: CredentialRef  # credential version being retired
    new_ref: CredentialRef  # replacement credential version
    account_key: Identifier  # account identity confirmed by authority
    new_credential_available: bool  # replacement secret resolvable in provider
    required_permissions_verified: bool  # account has required permissions
    consumer_handover_confirmed: bool  # consuming module confirmed handover
    protective_obligations_preserved: bool  # existing protections remain active
    credential_version_match: bool  # new_ref.version == old_ref.version + 1
    verified_at: UtcTime  # when the authority verified the evidence
    verifier_module: Identifier  # module that issued the evidence
    authority: Identifier  # trusted verifier authority that issued this evidence


# ---------------------------------------------------------------------------
# Credential revocation evidence
# ---------------------------------------------------------------------------


class CredentialRevocationEvidence(Contract):
    """Authoritative evidence that retiring a credential is safe.

    Revocation must not rest on a caller-supplied boolean alone.  The
    evidence is bound to the exact revocation operation identity, credential
    reference, account and purpose, and is issued by a trusted authority
    that confirms no unresolved protective obligations depend on the
    credential.
    """

    schema_version: Literal[1] = 1
    evidence_id: Identifier  # Unique evidence identifier, issued by the authority
    operation_id: Identifier  # revocation operation identity
    ref: CredentialRef  # credential reference being retired
    account_key: Identifier  # account identity confirmed by authority
    purpose: CredentialPurpose  # purpose of the credential being retired
    protective_obligations_resolved: (
        bool  # authority confirms no unresolved obligations depend on it
    )
    verified_at: UtcTime  # when the authority verified the evidence
    verifier_module: Identifier  # module that issued the evidence
    authority: Identifier  # trusted protection authority that issued this evidence


# ---------------------------------------------------------------------------
# Trusted authorization verifier
# ---------------------------------------------------------------------------


@runtime_checkable
class CredentialAuthorizationVerifier(Protocol):
    """Narrowly scoped trusted authorization verification interface.

    Implementations validate that a CredentialAuthorizationContext was
    issued by a trusted authority, has not expired, has not been revoked,
    and is valid for the exact account, purpose, operation capability,
    consuming module, and fencing evidence presented.

    Synthetic implementations are used for offline qualification.  No
    DM-3 authentication or HTTP infrastructure is implemented here.
    """

    def verify(
        self,
        *,
        context: CredentialAuthorizationContext,
        account_key: Identifier,
        purpose: CredentialPurpose,
        capability: CredentialOperationCapability,
    ) -> None:
        """Verify the authorization context is trusted and valid.

        Raises ValueError if the context is forged, expired, revoked,
        stale, wrong-account, wrong-purpose, wrong-operation, or the
        fencing evidence does not match the authority's records.
        """
        ...

    def is_revoked(self, *, fencing_token: Fence) -> bool:
        """Return True if the fencing token has been revoked by the authority."""
        ...


# ---------------------------------------------------------------------------
# Trusted protection authority for credential retirement and rotation evidence
# ---------------------------------------------------------------------------


PROTECTION_EVIDENCE_VALIDITY_SECONDS = 300


class SyntheticProtectionAuthority:
    """Trusted synthetic protection authority for offline qualification.

    Issues and verifies CredentialRevocationEvidence and
    RotationHandoverEvidence.  Evidence is bound to the exact operation,
    credential reference, account, and purpose.  Caller-created evidence
    is rejected: only evidence issued by this authority instance is accepted.
    """

    def __init__(
        self, *, authority_id: Identifier = "dashboard-management-protection-authority"
    ) -> None:
        self._authority_id = authority_id
        self._revocation_evidence: dict[str, CredentialRevocationEvidence] = {}
        self._handover_evidence: dict[str, RotationHandoverEvidence] = {}
        self._revoked: set[str] = set()
        self._expires: dict[str, datetime] = {}
        self._lock = RLock()

    # -- revocation evidence -------------------------------------------------

    def issue_revocation_evidence(
        self,
        *,
        operation_id: Identifier,
        ref: CredentialRef,
        account_key: Identifier,
        purpose: CredentialPurpose,
        protective_obligations_resolved: bool,
        verifier_module: Identifier,
        ttl_seconds: int = PROTECTION_EVIDENCE_VALIDITY_SECONDS,
    ) -> CredentialRevocationEvidence:
        """Issue revocation evidence bound to the exact operation parameters."""
        import uuid
        from datetime import UTC, datetime

        now = datetime.now(UTC)
        evidence = CredentialRevocationEvidence(
            schema_version=1,
            evidence_id=f"revocation-{uuid.uuid4().hex[:12]}",
            operation_id=operation_id,
            ref=ref,
            account_key=account_key,
            purpose=purpose,
            protective_obligations_resolved=protective_obligations_resolved,
            verified_at=now,
            verifier_module=verifier_module,
            authority=self._authority_id,
        )
        with self._lock:
            self._revocation_evidence[str(evidence.evidence_id)] = evidence
            self._expires[str(evidence.evidence_id)] = datetime.fromtimestamp(
                now.timestamp() + ttl_seconds, tz=UTC
            )
        return evidence

    def verify_revocation_evidence(
        self,
        *,
        evidence: CredentialRevocationEvidence,
        operation_id: Identifier,
        ref: CredentialRef,
        account_key: Identifier,
        purpose: CredentialPurpose,
        max_age_seconds: int = PROTECTION_EVIDENCE_VALIDITY_SECONDS,
    ) -> None:
        """Verify revocation evidence is genuine, unrevoked, fresh, and bound
        to the exact operation parameters."""
        from datetime import UTC, datetime

        if evidence.authority != self._authority_id:
            raise ValueError("revocation evidence was not issued by this protection authority")
        if str(evidence.evidence_id) not in self._revocation_evidence:
            raise ValueError(
                "revocation evidence was not issued by this protection authority instance"
            )
        issued = self._revocation_evidence[str(evidence.evidence_id)]
        if datetime.now(UTC) >= self._expires[str(evidence.evidence_id)]:
            raise ValueError("revocation evidence has expired")
        if str(evidence.evidence_id) in self._revoked:
            raise ValueError("revocation evidence has been revoked")
        # Freshness: evidence must not be stale
        age = (datetime.now(UTC) - evidence.verified_at).total_seconds()
        if not 0 <= age <= max_age_seconds:
            raise ValueError("revocation evidence is stale; protection confirmation has expired")
        # Compare against originally issued immutable copy
        if evidence.operation_id != issued.operation_id:
            raise ValueError("revocation evidence operation identity was altered after issuance")
        if str(evidence.ref) != str(issued.ref):
            raise ValueError("revocation evidence credential reference was altered after issuance")
        if evidence.account_key != issued.account_key:
            raise ValueError("revocation evidence account was altered after issuance")
        if evidence.purpose != issued.purpose:
            raise ValueError("revocation evidence purpose was altered after issuance")
        if evidence.protective_obligations_resolved != issued.protective_obligations_resolved:
            raise ValueError("revocation evidence protection resolution was altered after issuance")
        if evidence.verified_at != issued.verified_at:
            raise ValueError("revocation evidence verified_at was altered after issuance")
        if evidence.verifier_module != issued.verifier_module:
            raise ValueError("revocation evidence verifier module was altered after issuance")
        # Presented parameters must match the issued copy
        if str(operation_id) != str(issued.operation_id):
            raise ValueError(
                "revocation evidence operation identity does not match requested operation"
            )
        if str(ref) != str(issued.ref):
            raise ValueError(
                "revocation evidence credential reference does not match requested ref"
            )
        if account_key != issued.account_key:
            raise ValueError("revocation evidence account does not match requested account")
        if purpose != issued.purpose:
            raise ValueError("revocation evidence purpose does not match requested purpose")
        if not evidence.protective_obligations_resolved:
            raise ValueError("protective obligations not resolved; credential retention required")

    def revoke(self, *, evidence_id: Identifier) -> None:
        """Revoke a revocation evidence by its evidence id."""
        with self._lock:
            self._revoked.add(str(evidence_id))

    # -- handover evidence --------------------------------------------------

    def issue_handover_evidence(
        self,
        *,
        operation_id: Identifier,
        old_ref: CredentialRef,
        new_ref: CredentialRef,
        account_key: Identifier,
        new_credential_available: bool,
        required_permissions_verified: bool,
        consumer_handover_confirmed: bool,
        protective_obligations_preserved: bool,
        credential_version_match: bool,
        verifier_module: Identifier,
        ttl_seconds: int = PROTECTION_EVIDENCE_VALIDITY_SECONDS,
    ) -> RotationHandoverEvidence:
        """Issue rotation handover evidence bound to the exact operation parameters."""
        import uuid
        from datetime import UTC, datetime

        now = datetime.now(UTC)
        evidence = RotationHandoverEvidence(
            schema_version=1,
            evidence_id=f"handover-{uuid.uuid4().hex[:12]}",
            operation_id=operation_id,
            old_ref=old_ref,
            new_ref=new_ref,
            account_key=account_key,
            new_credential_available=new_credential_available,
            required_permissions_verified=required_permissions_verified,
            consumer_handover_confirmed=consumer_handover_confirmed,
            protective_obligations_preserved=protective_obligations_preserved,
            credential_version_match=credential_version_match,
            verified_at=now,
            verifier_module=verifier_module,
            authority=self._authority_id,
        )
        with self._lock:
            self._handover_evidence[str(evidence.evidence_id)] = evidence
            self._expires[str(evidence.evidence_id)] = datetime.fromtimestamp(
                now.timestamp() + ttl_seconds, tz=UTC
            )
        return evidence

    def verify_handover_evidence(
        self,
        *,
        evidence: RotationHandoverEvidence,
        operation_id: Identifier,
        old_ref: CredentialRef,
        new_ref: CredentialRef,
        account_key: Identifier,
        max_age_seconds: int = PROTECTION_EVIDENCE_VALIDITY_SECONDS,
    ) -> None:
        """Verify handover evidence is genuine, unrevoked, fresh, and bound
        to the exact operation parameters."""
        from datetime import UTC, datetime

        if evidence.authority != self._authority_id:
            raise ValueError("handover evidence was not issued by this protection authority")
        if str(evidence.evidence_id) not in self._handover_evidence:
            raise ValueError(
                "handover evidence was not issued by this protection authority instance"
            )
        issued = self._handover_evidence[str(evidence.evidence_id)]
        if datetime.now(UTC) >= self._expires[str(evidence.evidence_id)]:
            raise ValueError("handover evidence has expired")
        if str(evidence.evidence_id) in self._revoked:
            raise ValueError("handover evidence has been revoked")
        # Freshness: evidence must not be stale
        age = (datetime.now(UTC) - evidence.verified_at).total_seconds()
        if not 0 <= age <= max_age_seconds:
            raise ValueError("handover evidence is stale; protection confirmation has expired")
        # Compare against originally issued immutable copy
        if evidence.operation_id != issued.operation_id:
            raise ValueError("handover evidence operation identity was altered after issuance")
        if str(evidence.old_ref) != str(issued.old_ref):
            raise ValueError("handover evidence old_ref was altered after issuance")
        if str(evidence.new_ref) != str(issued.new_ref):
            raise ValueError("handover evidence new_ref was altered after issuance")
        if evidence.account_key != issued.account_key:
            raise ValueError("handover evidence account was altered after issuance")
        if evidence.new_credential_available != issued.new_credential_available:
            raise ValueError(
                "handover evidence new_credential_available was altered after issuance"
            )
        if evidence.required_permissions_verified != issued.required_permissions_verified:
            raise ValueError(
                "handover evidence required_permissions_verified was altered after issuance"
            )
        if evidence.consumer_handover_confirmed != issued.consumer_handover_confirmed:
            raise ValueError(
                "handover evidence consumer_handover_confirmed was altered after issuance"
            )
        if evidence.protective_obligations_preserved != issued.protective_obligations_preserved:
            raise ValueError(
                "handover evidence protective_obligations_preserved was altered after issuance"
            )
        if evidence.credential_version_match != issued.credential_version_match:
            raise ValueError(
                "handover evidence credential_version_match was altered after issuance"
            )
        if evidence.verified_at != issued.verified_at:
            raise ValueError("handover evidence verified_at was altered after issuance")
        if evidence.verifier_module != issued.verifier_module:
            raise ValueError("handover evidence verifier module was altered after issuance")
        # Presented parameters must match the issued copy
        if str(operation_id) != str(issued.operation_id):
            raise ValueError(
                "handover evidence operation identity does not match requested operation"
            )
        if str(old_ref) != str(issued.old_ref):
            raise ValueError("handover evidence old_ref does not match requested old_ref")
        if str(new_ref) != str(issued.new_ref):
            raise ValueError("handover evidence new_ref does not match requested new_ref")
        if account_key != issued.account_key:
            raise ValueError("handover evidence account does not match requested account")
        # Authenticity establishes who reported a result, not that it was safe.
        conditions = (
            evidence.new_credential_available,
            evidence.required_permissions_verified,
            evidence.consumer_handover_confirmed,
            evidence.protective_obligations_preserved,
            evidence.credential_version_match,
        )
        if not all(value is True for value in conditions):
            raise ValueError("mandatory handover safety conditions not established positively")
        _, old_version = parse_credential_ref(old_ref)
        _, new_version = parse_credential_ref(new_ref)
        if old_ref == new_ref or new_version != old_version + 1:
            raise ValueError("handover credential versions do not form an exact successor pair")


__all__ = [
    "CredentialAuthorizationContext",
    "CredentialAuthorizationVerifier",
    "CredentialEntry",
    "CredentialMetadata",
    "CredentialOperationCapability",
    "CredentialPurpose",
    "CredentialProvider",
    "CredentialRef",
    "CredentialRefError",
    "CredentialResolutionResult",
    "CredentialRevocationEvidence",
    "CredentialVersion",
    "ContractError",
    "Identifier",
    "RotationHandoverEvidence",
    "SyntheticProtectionAuthority",
    "format_credential_ref",
    "new_credential_ref",
    "parse_credential_ref",
]


class CredentialResolutionResult(Contract):
    """Authorized internal secret resolution result.

    The secret exists transiently in authorized process memory only.
    This contract must never be serialized to browser storage, logs,
    responses or audit records.
    """

    schema_version: Literal[1] = 1
    ref: CredentialRef
    secret: SecretStr  # Transient plaintext in authorized process memory only
    purpose: CredentialPurpose
    resolved_at: UtcTime
    ttl_seconds: int  # Field(ge=1, le=300) equivalent

    @model_validator(mode="after")
    def _coherent_result(self) -> Self:
        if not (1 <= self.ttl_seconds <= 300):
            raise ValueError("Resolution TTL must be between 1 and 300 seconds")
        if self.resolved_at is None:
            raise ValueError("Resolution timestamp required")
        return self

    def __repr__(self) -> str:
        """Redacted representation — secret never appears in repr."""
        return (
            f"CredentialResolutionResult("
            f"schema_version={self.schema_version!r}, "
            f"ref={self.ref!r}, "
            f"secret=**********, "
            f"purpose={self.purpose!r}, "
            f"resolved_at={self.resolved_at!r}, "
            f"ttl_seconds={self.ttl_seconds!r})"
        )
