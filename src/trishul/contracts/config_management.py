"""Versioned configuration record contracts and lifecycle state machine.

Configuration records live in a separate SQLite store (not the active risk or
execution ledger).  Records never contain resolved secrets — only opaque
credential references.  Each record tracks a desired version separately from
the applied version, with optimistic concurrency and explicit lifecycle
states.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from threading import RLock
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .credential import CredentialPurpose, CredentialRef
from .types import Contract, Digest, Identifier, UtcTime

ConfigState = Literal[
    "draft",
    "validated",
    "awaiting_approval",
    "approved",
    "applying",
    "applied",
    "validation_failed",
    "rejected",
    "conflict",
    "restart_required",
    "application_failed",
    "application_outcome_unknown",
    "superseded",
    "rollback_pending",
    "rolled_back",
]

# Legal state transitions: current state -> set of permitted next states.
# A transition is only valid when accompanied by the applicable authorization
# and, for applying->applied, authoritative confirmation.
LEGAL_TRANSITIONS: dict[ConfigState, frozenset[ConfigState]] = {
    "draft": frozenset({"validated", "validation_failed", "conflict"}),
    "validated": frozenset({"awaiting_approval", "approved", "rejected", "conflict"}),
    "awaiting_approval": frozenset({"approved", "rejected", "conflict"}),
    "approved": frozenset({"applying", "rejected", "conflict", "restart_required"}),
    "applying": frozenset(
        {
            "applied",
            "rolled_back",
            "application_failed",
            "application_outcome_unknown",
            "conflict",
            "restart_required",
        }
    ),
    "applied": frozenset({"superseded", "rollback_pending", "restart_required", "conflict"}),
    "validation_failed": frozenset({"draft", "rejected", "conflict"}),
    "rejected": frozenset({"draft", "conflict"}),
    "conflict": frozenset({"draft", "validated", "rejected"}),
    "restart_required": frozenset({"applying", "applied", "rejected", "conflict"}),
    "application_failed": frozenset({"applying", "rejected", "restart_required", "conflict"}),
    "application_outcome_unknown": frozenset(
        {
            "applying",
            "applied",
            "application_failed",
            "rolled_back",
            "rejected",
            "restart_required",
            "conflict",
        }
    ),
    "superseded": frozenset({"validated", "rollback_pending", "rejected", "conflict"}),
    "rollback_pending": frozenset({"approved", "rolled_back", "applied", "rejected", "conflict"}),
    "rolled_back": frozenset({"draft", "validated", "rejected", "conflict"}),
}


def is_legal_transition(from_state: ConfigState, to_state: ConfigState) -> bool:
    """Return True if the state transition is permitted by the lifecycle."""
    return to_state in LEGAL_TRANSITIONS.get(from_state, frozenset())


# ---------------------------------------------------------------------------
# Typed configuration payloads (DM-F04)
#
# Replaces unrestricted dict[str, Any] payloads with explicit typed,
# validated contracts for the authorized foundation scope.  Credentials
# are represented by validated opaque CredentialRef values only — never
# plaintext secrets.  Unknown fields are rejected (extra="forbid").
# ---------------------------------------------------------------------------


class AccountConfigPayload(Contract):
    """Typed account configuration payload (foundation scope).

    Derived from existing account identity and credential contracts.
    Execution defaults to disabled; must be explicitly enabled after
    separate qualification and authorization.
    """

    schema_version: Literal[1] = 1
    type: Literal["account"] = "account"
    alias: Identifier  # Globally unique operator-facing alias
    account_number: str
    login_id: str | None = None
    broker: str
    platform: str
    server: str
    environment: Literal["demo", "live"]
    account_type: str
    currency: str
    execution_enabled: bool = False  # New accounts default execution disabled
    terminal_path: str | None = None
    investor_read_only: bool = False
    prop_firm: str | None = None
    account_group: str | None = None
    rule_mode: Literal["automatic", "manual", "hybrid"] = "manual"


class CredentialConfigPayload(Contract):
    """Typed credential configuration payload (foundation scope).

    References credentials by opaque CredentialRef only.  Never contains
    plaintext secret material.
    """

    schema_version: Literal[1] = 1
    type: Literal["credential"] = "credential"
    credref: CredentialRef
    purpose: CredentialPurpose
    provider: str
    account_key: Identifier


ConfigPayload = Annotated[
    AccountConfigPayload | CredentialConfigPayload,
    Field(discriminator="type"),
]


# ---------------------------------------------------------------------------
# Audit history
# ---------------------------------------------------------------------------


class ConfigAuditEntry(Contract):
    """Immutable audit entry for a configuration record transition."""

    schema_version: Literal[1] = 1
    entry_id: Identifier
    operation_id: Identifier
    from_state: ConfigState | None
    to_state: ConfigState
    actor: Identifier
    reason: str
    at: UtcTime
    payload_digest: Digest | None = None
    approval_required: bool = False
    approval_granted: bool = False
    approver: Identifier | None = None

    @model_validator(mode="after")
    def _coherent_entry(self) -> Self:
        if self.approval_granted and self.approver is None:
            raise ValueError("approval grant requires an approver")
        # Authorization to approve is enforced at the transition level
        # (ConfigurationLifecycle.approve / store.transition), not here.
        return self


# ---------------------------------------------------------------------------
# Trusted configuration approval (Correction 4)
# ---------------------------------------------------------------------------
#
# Approval evidence binds immutable configuration identity, exact version,
# canonical payload digest, account/module scope, approval authority identity,
# operation identity, and validity/freshness window.  It is issued by a
# trusted SyntheticApprovalAuthority.  A caller-supplied boolean or an
# arbitrary approver string does not constitute approval evidence.


class ApprovalEvidence(Contract):
    """Authoritative approval evidence bound to an exact configuration operation.

    Issued by a trusted SyntheticApprovalAuthority.  Binds immutable
    configuration identity, exact version, canonical payload digest, account
    or module scope, approval authority identity, operation identity, and
    validity/freshness window.
    """

    schema_version: Literal[1] = 1
    evidence_id: Identifier
    config_id: Identifier
    version: int
    payload_digest: Digest | None = None
    account_key: Identifier | None = None
    module: Identifier
    authority: Identifier
    operation_id: Identifier
    issued_at: UtcTime
    expires_at: UtcTime
    revoked_at: UtcTime | None = None

    @model_validator(mode="after")
    def _coherent_evidence(self) -> Self:
        if self.expires_at <= self.issued_at:
            raise ValueError("approval evidence must have a positive validity window")
        if self.version < 1:
            raise ValueError("approval evidence version must be at least 1")
        return self

    @property
    def is_expired(self) -> bool:
        return datetime.now(UTC) >= self.expires_at

    @property
    def is_revoked(self) -> bool:
        return self.revoked_at is not None


# ---------------------------------------------------------------------------
# Authoritative application and reconciliation (Correction 5)
# ---------------------------------------------------------------------------
#
# Application confirmation evidence binds the operation to the original
# configuration identity, immutable version and payload digest.  It is
# issued by a SyntheticApplicationDelegate after an authoritative delegate
# confirms (or rejects) application.  A caller-supplied boolean cannot
# resolve an unknown outcome.


class ApplicationConfirmation(Contract):
    """Authoritative confirmation of a configuration application outcome.

    Issued by a SyntheticApplicationDelegate.  Binds the operation to the
    original configuration identity, immutable version, payload digest,
    delegate identity, operation identity, and outcome.
    """

    schema_version: Literal[1] = 1
    confirmation_id: Identifier
    config_id: Identifier
    version: int
    payload_digest: Digest | None = None
    delegate: Identifier
    operation_id: Identifier
    outcome: Literal["applied", "rejected", "not_applied"]
    issued_at: UtcTime
    authority: Identifier

    @model_validator(mode="after")
    def _coherent_confirmation(self) -> Self:
        if self.version < 1:
            raise ValueError("application confirmation version must be at least 1")
        return self


class ApplicationIntent(Contract):
    """External operation identity, independent of later lifecycle event IDs."""

    schema_version: Literal[1] = 1
    operation_id: Identifier
    config_id: Identifier
    version: int = Field(ge=1)
    payload_digest: Digest
    delegate: Identifier
    authority: Identifier
    outcome: Literal["unknown", "applied", "rejected", "not_applied"] = "unknown"


class SyntheticApplicationDelegate:
    """Synthetic authoritative delegate for offline qualification.

    Simulates an external module that authoritatively applies (or rejects)
    a configuration.  Can be configured per operation to succeed, reject,
    or lose the acknowledgement (unknown outcome).
    """

    def __init__(self, *, delegate_id: Identifier = "shiva") -> None:
        self._delegate_id = delegate_id
        self._instance_id = f"synthetic-delegate-{uuid.uuid4().hex}"
        self._outcomes: dict[str, Literal["applied", "rejected", "not_applied", "unknown"]] = {}
        self._lock = RLock()
        self._confirmations: dict[str, ApplicationConfirmation] = {}
        self._revoked: set[str] = set()

    @property
    def delegate_id(self) -> Identifier:
        return self._delegate_id

    @property
    def instance_id(self) -> Identifier:
        return self._instance_id

    def revoke(self, *, confirmation_id: Identifier) -> None:
        with self._lock:
            self._revoked.add(str(confirmation_id))

    def set_outcome(
        self,
        *,
        operation_id: Identifier,
        outcome: Literal["applied", "rejected", "not_applied", "unknown"],
    ) -> None:
        """Pre-configure the delegate's outcome for an operation."""
        with self._lock:
            self._outcomes[str(operation_id)] = outcome

    def apply(
        self,
        *,
        config_id: Identifier,
        version: int,
        payload_digest: Digest | None,
        delegate: Identifier,
        operation_id: Identifier,
    ) -> ApplicationConfirmation | None:
        """Authoritatively apply the configuration.

        Returns ApplicationConfirmation with the configured outcome, or
        None when the outcome is "unknown" (lost acknowledgement).
        Raises ValueError if the delegate identity does not match.
        """
        if delegate != self._delegate_id:
            raise ValueError(f"delegate {delegate} is not this authority")
        now = datetime.now(UTC)
        with self._lock:
            outcome = self._outcomes.pop(str(operation_id), "applied")
        if outcome == "unknown":
            # Lost acknowledgement: no confirmation issued
            return None
        confirmation = ApplicationConfirmation(
            schema_version=1,
            confirmation_id=f"appconf-{uuid.uuid4().hex[:12]}",
            config_id=config_id,
            version=version,
            payload_digest=payload_digest,
            delegate=delegate,
            operation_id=operation_id,
            outcome=outcome,
            issued_at=now,
            authority=self._delegate_id,
        )
        with self._lock:
            self._confirmations[str(confirmation.confirmation_id)] = confirmation
        return confirmation

    def verify(
        self,
        *,
        confirmation: ApplicationConfirmation,
        config_id: Identifier,
        version: int,
        payload_digest: Digest | None,
        delegate: Identifier,
        operation_id: Identifier,
    ) -> None:
        """Verify confirmation is valid and bound to exact parameters.  The
        presented confirmation is compared against the originally issued
        immutable copy from this delegate instance; a different delegate
        instance sharing the same name cannot forge valid confirmations."""
        if confirmation.authority != self._delegate_id:
            raise ValueError("application confirmation was not issued by this delegate")
        # Genuine issuance by THIS delegate instance: a different delegate
        # instance with the same delegate_id cannot forge valid confirmations.
        if str(confirmation.confirmation_id) not in self._confirmations:
            raise ValueError("application confirmation was not issued by this delegate instance")
        if str(confirmation.confirmation_id) in self._revoked:
            raise ValueError("application confirmation has been revoked")
        age = (datetime.now(UTC) - confirmation.issued_at).total_seconds()
        if not 0 <= age <= 300:
            raise ValueError("application confirmation is stale or future dated")
        issued = self._confirmations[str(confirmation.confirmation_id)]
        # Compare the presented confirmation against the originally issued
        # immutable copy.  Altered config, version, payload digest, delegate,
        # operation or outcome are rejected even when caller-supplied
        # parameters match the mutated confirmation.
        if confirmation.config_id != issued.config_id:
            raise ValueError("application confirmation config identity was altered after issuance")
        if confirmation.version != issued.version:
            raise ValueError("application confirmation version was altered after issuance")
        if confirmation.payload_digest != issued.payload_digest:
            raise ValueError("application confirmation payload digest was altered after issuance")
        if confirmation.delegate != issued.delegate:
            raise ValueError("application confirmation delegate was altered after issuance")
        if confirmation.operation_id != issued.operation_id:
            raise ValueError(
                "application confirmation operation identity was altered after issuance"
            )
        if confirmation.outcome != issued.outcome:
            raise ValueError("application confirmation outcome was altered after issuance")
        if confirmation.issued_at != issued.issued_at:
            raise ValueError("application confirmation issued_at was altered after issuance")
        # Presented parameters must also match the issued copy.
        if config_id != issued.config_id:
            raise ValueError(
                "application confirmation config identity does not match requested config"
            )
        if version != issued.version:
            raise ValueError("application confirmation version does not match requested version")
        if payload_digest != issued.payload_digest:
            raise ValueError(
                "application confirmation payload digest does not match requested digest"
            )
        if delegate != issued.delegate:
            raise ValueError("application confirmation delegate does not match requested delegate")
        if operation_id != issued.operation_id:
            raise ValueError(
                "application confirmation operation identity does not match requested operation"
            )


class SyntheticApprovalAuthority:
    """Trusted synthetic approval authority for offline qualification.

    Issues ApprovalEvidence bound to an exact configuration identity, version,
    payload digest, account/module scope, operation identity, and validity
    window.  Verifies evidence on use: binding, expiry, revocation, and
    issuance by this authority.
    """

    def __init__(
        self, *, authority_id: Identifier = "dashboard-management-approval-authority"
    ) -> None:
        self._authority_id = authority_id
        self._issued: dict[str, ApprovalEvidence] = {}
        self._revoked: set[str] = set()
        self._lock = RLock()

    def issue_evidence(
        self,
        *,
        config_id: Identifier,
        version: int,
        payload_digest: Digest | None,
        account_key: Identifier | None,
        module: Identifier,
        operation_id: Identifier,
        ttl_seconds: int = 300,
    ) -> ApprovalEvidence:
        """Issue approval evidence bound to the exact operation parameters."""
        now = datetime.now(UTC)
        expires_at = datetime.fromtimestamp(now.timestamp() + ttl_seconds, tz=UTC)
        evidence = ApprovalEvidence(
            schema_version=1,
            evidence_id=f"approval-{uuid.uuid4().hex[:12]}",
            config_id=config_id,
            version=version,
            payload_digest=payload_digest,
            account_key=account_key,
            module=module,
            authority=self._authority_id,
            operation_id=operation_id,
            issued_at=now,
            expires_at=expires_at,
        )
        with self._lock:
            self._issued[str(evidence.evidence_id)] = evidence
        return evidence

    def verify(
        self,
        *,
        evidence: ApprovalEvidence,
        config_id: Identifier,
        version: int,
        payload_digest: Digest | None,
        account_key: Identifier | None,
        module: Identifier,
        operation_id: Identifier,
    ) -> None:
        """Verify evidence is valid, unrevoked, unexpired, and bound to the
        exact operation parameters.  The presented evidence is compared
        field-by-field against the originally issued immutable copy; caller
        parameters alone are never sufficient.  Raises ValueError on any
        mismatch."""
        if evidence.authority != self._authority_id:
            raise ValueError("approval evidence was not issued by this authority")
        # Genuine issuance by THIS authority instance: a different authority
        # instance with the same authority_id cannot forge valid evidence.
        if str(evidence.evidence_id) not in self._issued:
            raise ValueError("approval evidence was not issued by this authority instance")
        issued = self._issued[str(evidence.evidence_id)]
        if str(evidence.evidence_id) in self._revoked:
            raise ValueError("approval evidence has been revoked")
        if evidence.is_expired:
            raise ValueError("approval evidence has expired")
        if evidence.issued_at > datetime.now(UTC) or evidence.revoked_at is not None:
            raise ValueError("approval evidence is future dated or revoked")
        # Compare the presented evidence against the originally issued
        # immutable copy.  Altered config identity, version, payload digest,
        # account, module, operation or validity windows are rejected even
        # when caller-supplied parameters match the mutated evidence.
        if evidence.config_id != issued.config_id:
            raise ValueError("approval evidence config identity was altered after issuance")
        if evidence.version != issued.version:
            raise ValueError("approval evidence version was altered after issuance")
        if evidence.payload_digest != issued.payload_digest:
            raise ValueError("approval evidence payload digest was altered after issuance")
        if evidence.account_key != issued.account_key:
            raise ValueError("approval evidence account scope was altered after issuance")
        if evidence.module != issued.module:
            raise ValueError("approval evidence module scope was altered after issuance")
        if evidence.operation_id != issued.operation_id:
            raise ValueError("approval evidence operation identity was altered after issuance")
        if evidence.issued_at != issued.issued_at:
            raise ValueError("approval evidence issued_at was altered after issuance")
        if evidence.expires_at != issued.expires_at:
            raise ValueError("approval evidence expires_at was altered after issuance")
        # Presented parameters must also match the issued copy (and each other).
        if config_id != issued.config_id:
            raise ValueError("approval evidence config identity does not match requested config")
        if version != issued.version:
            raise ValueError("approval evidence version does not match requested version")
        if payload_digest != issued.payload_digest:
            raise ValueError("approval evidence payload digest does not match requested digest")
        if account_key != issued.account_key:
            raise ValueError("approval evidence account scope does not match requested account")
        if module != issued.module:
            raise ValueError("approval evidence module scope does not match requested module")
        if operation_id != issued.operation_id:
            raise ValueError(
                "approval evidence operation identity does not match requested operation"
            )

    def revoke(self, *, evidence_id: Identifier) -> None:
        """Revoke an approval evidence by its evidence id."""
        with self._lock:
            self._revoked.add(str(evidence_id))

    def is_revoked(self, *, evidence_id: Identifier) -> bool:
        """Return True if the evidence id has been revoked."""
        with self._lock:
            return str(evidence_id) in self._revoked


# ---------------------------------------------------------------------------
# Configuration record
# ---------------------------------------------------------------------------


class ConfigRecord(Contract):
    """Versioned configuration record.

    Never contains resolved secrets.  Credentials are referenced by opaque
    CredentialRef values only.  The desired_version tracks what the owner
    wants applied; applied_version tracks what the authoritative module has
    confirmed as applied.  They may differ during application or after
    partial failure.
    """

    schema_version: Literal[1] = 1
    config_id: Identifier  # Immutable internal identity; never reassigned
    account_key: Identifier | None = None  # Operator-facing alias scope
    module: Identifier  # e.g. "shiva", "brahma", "risk_authority", "guardian"
    desired_version: int  # >= 1
    applied_version: int  # >= 0; 0 means never applied
    state: ConfigState
    payload: ConfigPayload  # Typed, validated configuration values; credref-only for secrets
    operation_id: Identifier  # Durable operation identity (optimistic concurrency)
    expected_version: int  # Version the caller last saw; for conflict detection
    audit: tuple[ConfigAuditEntry, ...] = ()
    created_at: UtcTime
    updated_at: UtcTime
    requires_approval: bool = False
    restart_required: bool = False
    reconciliation_required: bool = False
    application_intent: ApplicationIntent | None = None
    approval_evidence: ApprovalEvidence | None = None
    rollback_version: int | None = None

    @model_validator(mode="after")
    def _coherent_record(self) -> Self:
        if self.desired_version < 1:
            raise ValueError("desired_version must be at least 1")
        if self.applied_version < 0:
            raise ValueError("applied_version must be nonnegative")
        if self.applied_version > self.desired_version:
            raise ValueError("applied_version cannot exceed an existing desired version")
        if self.expected_version < 0:
            raise ValueError("expected_version must be nonnegative")
        if self.state == "applied" and self.applied_version < self.desired_version:
            raise ValueError("applied state requires applied_version >= desired_version")
        if self.state == "applied" and self.applied_version == 0:
            raise ValueError("applied state requires a positive applied_version")
        if self.state == "application_outcome_unknown":
            # Outcome unknown: desired and applied may diverge; no assumption.
            pass
        if self.requires_approval and self.state == "approved":
            # Approval must be evidenced in audit
            if not any(e.to_state == "approved" and e.approval_granted for e in self.audit):
                raise ValueError("approved state with approval required needs approval evidence")
        return self

    @property
    def is_applied(self) -> bool:
        return self.state == "applied"

    @property
    def is_current(self) -> bool:
        return self.state == "applied" and self.applied_version == self.desired_version

    @property
    def has_pending_application(self) -> bool:
        return self.state in {"approved", "applying", "application_outcome_unknown"}

    @property
    def version_conflict(self) -> bool:
        return self.state == "conflict"


__all__ = [
    "ApplicationIntent",
    "AccountConfigPayload",
    "ApprovalEvidence",
    "ApplicationConfirmation",
    "ConfigAuditEntry",
    "ConfigPayload",
    "ConfigRecord",
    "ConfigState",
    "CredentialConfigPayload",
    "LEGAL_TRANSITIONS",
    "SyntheticApprovalAuthority",
    "SyntheticApplicationDelegate",
    "is_legal_transition",
]

# Resolve forward references now that all types are defined.
ConfigRecord.model_rebuild()
AccountConfigPayload.model_rebuild()
CredentialConfigPayload.model_rebuild()
ApplicationConfirmation.model_rebuild()
