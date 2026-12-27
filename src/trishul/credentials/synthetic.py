"""Deterministic synthetic credential service for offline qualification.

Implements the full CredentialService protocol using the SyntheticCredentialProvider
backend for secrets and SQLiteCredentialMetadataStore for durable non-secret
metadata and operation state.  Holds synthetic secrets in test memory only.
Never an automatic operational fallback.

All non-secret credential metadata and operation state is durable across
process restart through the shared SQLite persistence infrastructure.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import RLock
from typing import Literal

from pydantic import SecretStr

from trishul.contracts.credential import (
    CredentialAuthorizationContext,
    CredentialAuthorizationVerifier,
    CredentialMetadata,
    CredentialOperationCapability,
    CredentialProvider,
    CredentialPurpose,
    CredentialRef,
    CredentialResolutionResult,
    CredentialRevocationEvidence,
    CredentialVersion,
    RotationHandoverEvidence,
    SyntheticProtectionAuthority,
    new_credential_ref,
    parse_credential_ref,
)
from trishul.contracts.types import Fence, Identifier
from trishul.credentials.interface import (
    CredentialReadResult,
    CredentialResolutionOutcome,
    CredentialWriteResult,
)
from trishul.credentials.persistence import (
    CredentialMetadataStore,
    CredentialOperationRecord,
    SQLiteCredentialMetadataStore,
)
from trishul.credentials.providers import SyntheticCredentialProvider

Action = Literal["write", "replace", "rotate", "revoke", "confirm_rotate"]
ProtectionProof = CredentialRevocationEvidence | RotationHandoverEvidence
ReservationClaim = Callable[
    [
        str,
        CredentialAuthorizationContext,
        Action,
        CredentialRef | None,
        str | None,
        ProtectionProof | None,
    ],
    tuple[CredentialRef | None, str],
]


def _utc_now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------------------
# Synthetic trusted authorization verifier
# ---------------------------------------------------------------------------


class SyntheticAuthorizationVerifier:
    """Synthetic trusted authorization verifier for offline qualification.

    Validates that a CredentialAuthorizationContext was issued by a trusted
    authority, has not expired, has not been revoked, and is valid for the
    exact account, purpose, operation capability, consuming module, and
    fencing evidence presented.

    Not a DM-3 authentication or HTTP implementation.  Cooperative same-process
    and same-owner OS trust limitations apply; stronger production isolation
    is evaluated separately.
    """

    def __init__(self) -> None:
        self._revoked_fences: set[int] = set()
        self._issued_contexts: dict[str, CredentialAuthorizationContext] = {}
        self._lock = RLock()

    def issue_context(
        self,
        *,
        module: Identifier,
        operation: CredentialOperationCapability,
        account_key: Identifier,
        purpose: CredentialPurpose,
        fencing_token: Fence,
        ttl_seconds: int = 300,
        unresolved_protection: bool = False,
    ) -> CredentialAuthorizationContext:
        """Issue a trusted authorization context (synthetic authority)."""
        now = _utc_now()
        expires_at = datetime.fromtimestamp(now.timestamp() + ttl_seconds, tz=UTC)
        context = CredentialAuthorizationContext(
            schema_version=1,
            module=module,
            operation=operation,
            account_key=account_key,
            purpose=purpose,
            issued_at=now,
            expires_at=expires_at,
            fencing_token=fencing_token,
            unresolved_protection=unresolved_protection,
        )
        with self._lock:
            self._issued_contexts[str(context.fencing_token)] = context
        return context

    def verify(
        self,
        *,
        context: CredentialAuthorizationContext,
        account_key: Identifier,
        purpose: CredentialPurpose,
        capability: CredentialOperationCapability,
    ) -> None:
        """Verify the authorization context is trusted and valid.

        Raises ValueError if the context is forged, expired, revoked, stale,
        wrong-account, wrong-purpose, wrong-operation, or the fencing evidence
        does not match the authority's records.

        The presented context is compared field-by-field against the context
        originally issued by this authority instance (keyed by operation +
        fencing token).  Altered protection flags, account identity, purpose,
        validity windows, or capabilities are rejected even when the
        caller-supplied requested parameters match the mutated context.
        """
        now = _utc_now()

        # Context must not be expired
        if now < context.issued_at or now >= context.expires_at:
            raise ValueError("authorization context is not currently valid")

        # Look up the originally issued context by fencing token (unique per
        # issuance), not by str(operation) which changes when fields are mutated.
        context_key = str(context.fencing_token)
        with self._lock:
            issued = self._issued_contexts.get(context_key)
        if issued is None:
            raise ValueError("authorization context was not issued by a trusted authority")

        # Compare every field of the presented context against the originally
        # issued context.  Reject any alteration of protection flags, account
        # identity, purpose, validity windows, or capabilities.
        if context.module != issued.module:
            raise ValueError("authorization context module does not match issued context")
        if context.account_key != issued.account_key:
            raise ValueError("authorization context account does not match issued context")
        if context.purpose != issued.purpose:
            raise ValueError("authorization context purpose does not match issued context")
        if context.issued_at != issued.issued_at:
            raise ValueError("authorization context issued_at does not match issued context")
        if context.expires_at != issued.expires_at:
            raise ValueError("authorization context expires_at does not match issued context")
        if context.fencing_token != issued.fencing_token:
            raise ValueError("authorization context fencing token does not match issued context")
        if context.unresolved_protection != issued.unresolved_protection:
            raise ValueError(
                "authorization context unresolved_protection does not match issued context"
            )
        if context.operation.module != issued.operation.module:
            raise ValueError("authorization context operation module does not match issued context")
        if context.operation.operation != issued.operation.operation:
            raise ValueError("authorization context operation does not match issued context")
        if context.operation.is_execution != issued.operation.is_execution:
            raise ValueError("authorization context execution flag does not match issued context")

        # Requested parameters must match the issued context as well.
        if context.account_key != account_key:
            raise ValueError("authorization context account does not match requested account")
        if context.purpose != purpose:
            raise ValueError("authorization context purpose does not match requested purpose")
        if context.operation.module != capability.module:
            raise ValueError("authorization context module does not match requested capability")
        if context.operation.operation != capability.operation:
            raise ValueError("authorization context operation does not match requested capability")
        if context.operation.is_execution != capability.is_execution:
            raise ValueError(
                "authorization context execution flag does not match requested capability"
            )

        # Investor credentials must not be authorized for execution operations
        if purpose == "investor_password" and capability.is_execution:
            raise ValueError("investor credentials must not be authorized for execution operations")

        # Fencing token must not be revoked
        if self.is_revoked(fencing_token=context.fencing_token):
            raise ValueError("authorization context fencing token has been revoked")

    def is_revoked(self, *, fencing_token: Fence) -> bool:
        """Return True if the fencing token has been revoked by the authority."""
        with self._lock:
            return fencing_token in self._revoked_fences

    def revoke_fence(self, *, fencing_token: Fence) -> None:
        """Revoke a fencing token (synthetic authority)."""
        with self._lock:
            self._revoked_fences.add(fencing_token)


# ---------------------------------------------------------------------------
# Staged rotation record (no plaintext secret in long-lived records)
# ---------------------------------------------------------------------------


@dataclass
class _PendingRotation:
    """Staged rotation awaiting handover confirmation.

    The new_secret is NOT retained in this long-lived record.  It exists
    transiently in authorized process memory only during rotate_credential.
    """

    operation_id: str
    old_ref: CredentialRef
    new_ref: CredentialRef
    account_key: Identifier
    new_metadata: CredentialMetadata
    staged_at: datetime
    confirmed: bool = False
    rolled_back: bool = False


# ---------------------------------------------------------------------------
# Synthetic credential service (durable)
# ---------------------------------------------------------------------------


class SyntheticCredentialService:
    """Synthetic credential service implementation with durable metadata.

    Uses SyntheticCredentialProvider for secret storage (test memory only)
    and SQLiteCredentialMetadataStore for durable non-secret metadata and
    operation state.  For offline qualification only.
    """

    def __init__(
        self,
        *,
        provider: SyntheticCredentialProvider | None = None,
        metadata_store: CredentialMetadataStore | None = None,
        verifier: CredentialAuthorizationVerifier | None = None,
        protection_authority: SyntheticProtectionAuthority | None = None,
    ) -> None:
        self._provider = provider if provider is not None else SyntheticCredentialProvider()
        self._metadata = (
            metadata_store if metadata_store is not None else SQLiteCredentialMetadataStore()
        )
        self._verifier = verifier if verifier is not None else SyntheticAuthorizationVerifier()
        self._protection_authority = (
            SyntheticProtectionAuthority() if protection_authority is None else protection_authority
        )
        self._rotations: dict[str, _PendingRotation] = {}
        self._lock = RLock()
        self._reconstruct_rotations_from_store()
        self._reservation_claim: ReservationClaim | None = None

    def _bind_reservation_authority(self, claim: ReservationClaim) -> None:
        if self._reservation_claim is not None:
            raise ValueError("credential reservation authority already bound")
        self._reservation_claim = claim

    def _claim_reservation(
        self,
        identity: str,
        context: CredentialAuthorizationContext,
        action: Action,
        original: CredentialRef | None = None,
        rotation: str | None = None,
        proof: ProtectionProof | None = None,
    ) -> tuple[CredentialRef | None, str]:
        if self._reservation_claim is None:
            raise ValueError("credential reservation authority unavailable")
        return self._reservation_claim(identity, context, action, original, rotation, proof)

    def _known_destination(self, account: str, credential_id: str) -> bool:
        return any(
            parse_credential_ref(metadata.ref)[0] == credential_id
            for metadata in self._metadata.all_for_account(account_key=account)
        )

    def _reconstruct_rotations_from_store(self) -> None:
        """Reconstruct in-memory rotation state from the durable operation log.

        Called on construction so that restart recovery can inspect staged
        rotations whose metadata survived a process restart.  The new secret
        itself is never reconstructed -- it exists transiently in authorized
        process memory only -- so a rotated-but-unconfirmed credential remains
        unresolved until the owner re-confirms or retires it.
        """
        list_operations = getattr(self._metadata, "list_operations", None)
        if list_operations is None:
            return
        try:
            operations = list_operations(kind="rotate")
        except Exception:
            # A store without durable scan support leaves in-memory state as
            # the sole source of truth; reconcile then reports what it knows.
            return
        for op in operations:
            # Only non-terminal rotations need reconstruction.
            if op.status in {"confirmed", "rolled_back", "rejected"}:
                continue
            if op.ref is None or op.new_ref is None or op.purpose is None or op.version is None:
                continue
            metadata = self._metadata.get(ref=op.new_ref)
            if metadata is None:
                # The rotation was interrupted before the replacement metadata
                # was persisted.  Rebuild the minimum metadata needed to
                # identify the staged replacement; no secret is recovered.
                metadata = CredentialMetadata(
                    schema_version=1,
                    ref=op.new_ref,
                    purpose=op.purpose,
                    provider="synthetic",
                    account_key=op.account_key,
                    created_at=op.created_at,
                    version=op.version,
                )
            pending = _PendingRotation(
                operation_id=str(op.operation_id),
                old_ref=op.ref,
                new_ref=op.new_ref,
                account_key=op.account_key,
                new_metadata=metadata,
                staged_at=op.created_at,
                confirmed=op.rotation_phase == "confirmed",
                rolled_back=op.status == "rolled_back",
            )
            self._rotations[str(op.operation_id)] = pending

    # -- close ----------------------------------------------------------------

    def close(self) -> None:
        """Close the underlying durable store."""
        self._metadata.close()

    # -- authorization --------------------------------------------------------

    def _verify_authorization(
        self,
        *,
        context: CredentialAuthorizationContext,
        account_key: Identifier,
        purpose: CredentialPurpose,
        capability: CredentialOperationCapability,
    ) -> None:
        """Verify authorization through the trusted verifier."""
        self._verifier.verify(
            context=context,
            account_key=account_key,
            purpose=purpose,
            capability=capability,
        )

    # -- credential entry -----------------------------------------------------

    def write_credential(
        self,
        *,
        purpose: CredentialPurpose,
        provider: CredentialProvider,
        account_key: str,
        secret: str,
        authorization_context: CredentialAuthorizationContext,
        version: CredentialVersion = 1,
        _reservation: str | None = None,
    ) -> CredentialWriteResult:
        """Write-only credential entry.  The secret is never returned.

        Persists operation intent before provider mutation.  If the provider
        succeeds but metadata persistence fails, the outcome is uncertain and
        the previous state is preserved.
        """
        capability = CredentialOperationCapability(
            schema_version=1,
            module=authorization_context.module,
            operation=f"write_{purpose}",
            is_execution=False,
        )
        self._verify_authorization(
            context=authorization_context,
            account_key=account_key,
            purpose=purpose,
            capability=capability,
        )

        if _reservation is None:
            ref = new_credential_ref(credential_version=version)
            operation_id = f"write-{parse_credential_ref(ref)[0]}"
        else:
            if provider != "synthetic":
                raise ValueError("correlated write requires the synthetic provider")
            reserved, operation_id = self._claim_reservation(
                _reservation, authorization_context, "write"
            )
            if reserved is None:
                raise ValueError("missing credential destination")
            ref = reserved
        credential_id, destination_version = parse_credential_ref(ref)
        if destination_version != version or self._known_destination(account_key, credential_id):
            return CredentialWriteResult("conflict")
        target = f"trishul:{account_key}:{credential_id}"

        metadata = CredentialMetadata(
            schema_version=1,
            ref=ref,
            purpose=purpose,
            provider=provider,
            account_key=account_key,
            created_at=_utc_now(),
            version=version,
        )

        # Persist operation intent BEFORE provider mutation
        intent_record = CredentialOperationRecord(
            schema_version=1,
            operation_id=operation_id,
            kind="write",
            ref=ref,
            account_key=account_key,
            purpose=purpose,
            status="staged",
            version=version,
            created_at=_utc_now(),
            updated_at=_utc_now(),
        )
        self._metadata.record_operation(record=intent_record)

        try:
            ok = self._provider.create(target=target, secret=secret, attributes={})
        except OSError:
            self._metadata.update_operation(
                operation_id=operation_id,
                status="provider_failed",
                error_reason="provider write failed; metadata not persisted",
            )
            return CredentialWriteResult(
                outcome="uncertain",
                ref=ref,
                version=version,
                operation_id=operation_id,
                reason="provider write failed; metadata not persisted",
            )
        if not ok:
            self._metadata.update_operation(
                operation_id=operation_id,
                status="unavailable",
                error_reason="credential provider unavailable",
            )
            return CredentialWriteResult(
                outcome="unavailable",
                ref=ref,
                version=version,
                operation_id=operation_id,
                reason="credential provider unavailable",
            )

        # Provider succeeded; now persist metadata
        try:
            self._metadata.put(metadata=metadata)
        except Exception:
            self._metadata.update_operation(
                operation_id=operation_id,
                status="uncertain",
                error_reason="provider succeeded but metadata persistence failed",
            )
            return CredentialWriteResult(
                outcome="uncertain",
                ref=ref,
                version=version,
                operation_id=operation_id,
                reason="provider wrote secret but metadata persistence failed",
            )

        self._metadata.update_operation(
            operation_id=operation_id,
            status="success",
            error_reason=None,
        )
        return CredentialWriteResult(
            outcome="success",
            ref=ref,
            version=version,
            operation_id=operation_id,
        )

    # -- metadata read --------------------------------------------------------

    def read_metadata(
        self,
        *,
        ref: CredentialRef,
        account_key: str,
    ) -> CredentialReadResult:
        """Return redacted metadata for a reference.  Never returns the secret."""
        metadata = self._metadata.get(ref=ref)
        if metadata is None:
            return CredentialReadResult(
                outcome="not_found",
                reason="no metadata for this credential reference",
            )
        if metadata.account_key != account_key:
            return CredentialReadResult(
                outcome="rejected",
                reason="account key does not match credential ownership",
            )
        if metadata.is_revoked:
            return CredentialReadResult(
                outcome="rejected",
                reason="credential reference is revoked",
                metadata=metadata,
            )
        return CredentialReadResult(outcome="success", metadata=metadata)

    # -- authorized resolution ----------------------------------------------

    def resolve_secret(
        self,
        *,
        ref: CredentialRef,
        account_key: str,
        purpose: CredentialPurpose,
        authorization_context: CredentialAuthorizationContext,
    ) -> CredentialResolutionOutcome:
        """Authorized internal secret resolution through trusted verifier."""
        capability = CredentialOperationCapability(
            schema_version=1,
            module=authorization_context.module,
            operation=f"resolve_{purpose}",
            is_execution=False,
        )
        self._verify_authorization(
            context=authorization_context,
            account_key=account_key,
            purpose=purpose,
            capability=capability,
        )

        metadata = self._metadata.get(ref=ref)
        if metadata is None:
            return CredentialResolutionOutcome(
                outcome="not_found",
                reason="no metadata for this credential reference",
            )
        if metadata.account_key != account_key:
            return CredentialResolutionOutcome(
                outcome="rejected",
                reason="account key does not match credential ownership",
            )
        if metadata.is_revoked:
            return CredentialResolutionOutcome(
                outcome="rejected",
                reason="credential reference is revoked",
            )
        if metadata.purpose != purpose:
            return CredentialResolutionOutcome(
                outcome="rejected",
                reason="credential purpose does not match requested purpose",
            )
        credential_id, _ = parse_credential_ref(ref)
        target = f"trishul:{account_key}:{credential_id}"
        try:
            result = self._provider.read(target=target)
        except OSError:
            return CredentialResolutionOutcome(
                outcome="uncertain",
                reason="provider read failed; secret may or may not be retrievable",
            )
        if result is None:
            return CredentialResolutionOutcome(
                outcome="not_found",
                reason="secret not present in credential provider",
            )
        secret, _attributes = result
        resolution = CredentialResolutionResult(
            schema_version=1,
            ref=ref,
            secret=SecretStr(secret),
            purpose=purpose,
            resolved_at=_utc_now(),
            ttl_seconds=300,
        )
        return CredentialResolutionOutcome(outcome="success", resolution=resolution)

    # -- replace --------------------------------------------------------------

    def replace_credential(
        self,
        *,
        ref: CredentialRef,
        account_key: str,
        new_secret: str,
        authorization_context: CredentialAuthorizationContext,
        _reservation: str | None = None,
    ) -> CredentialWriteResult:
        """Replace a credential secret, staging a new version.

        Transactional: provider write and metadata update are coordinated.
        On failure, previous secret remains valid.
        """
        metadata = self._metadata.get(ref=ref)
        if metadata is None:
            return CredentialWriteResult(
                outcome="not_found",
                ref=ref,
                reason="no metadata for this credential reference",
            )
        if metadata.account_key != account_key:
            return CredentialWriteResult(
                outcome="rejected",
                ref=ref,
                reason="account key does not match credential ownership",
            )
        if metadata.is_revoked:
            return CredentialWriteResult(
                outcome="rejected",
                ref=ref,
                reason="credential reference is revoked",
            )

        capability = CredentialOperationCapability(
            schema_version=1,
            module=authorization_context.module,
            operation=f"replace_{metadata.purpose}",
            is_execution=False,
        )
        self._verify_authorization(
            context=authorization_context,
            account_key=account_key,
            purpose=metadata.purpose,
            capability=capability,
        )

        return self._stage_rotation(
            ref=ref,
            account_key=account_key,
            new_secret=new_secret,
            metadata=metadata,
            reservation=_reservation,
            context=authorization_context,
            action="replace",
        )

    # -- rotate ---------------------------------------------------------------

    def rotate_credential(
        self,
        *,
        ref: CredentialRef,
        account_key: str,
        new_secret: str,
        authorization_context: CredentialAuthorizationContext,
        _reservation: str | None = None,
    ) -> CredentialWriteResult:
        """Rotate a credential: stage replacement, validate, handover,
        confirm protection, retire old version.

        The new_secret exists transiently in authorized process memory only.
        It is NOT retained in _PendingRotation or any long-lived record.
        """
        metadata = self._metadata.get(ref=ref)
        if metadata is None:
            return CredentialWriteResult(
                outcome="not_found",
                ref=ref,
                reason="no metadata for this credential reference",
            )
        if metadata.account_key != account_key:
            return CredentialWriteResult(
                outcome="rejected",
                ref=ref,
                reason="account key does not match credential ownership",
            )
        if metadata.is_revoked:
            return CredentialWriteResult(
                outcome="rejected",
                ref=ref,
                reason="credential reference is revoked",
            )

        capability = CredentialOperationCapability(
            schema_version=1,
            module=authorization_context.module,
            operation=f"rotate_{metadata.purpose}",
            is_execution=False,
        )
        self._verify_authorization(
            context=authorization_context,
            account_key=account_key,
            purpose=metadata.purpose,
            capability=capability,
        )

        return self._stage_rotation(
            ref=ref,
            account_key=account_key,
            new_secret=new_secret,
            metadata=metadata,
            reservation=_reservation,
            context=authorization_context,
            action="rotate",
        )

    def _stage_rotation(
        self,
        *,
        ref: CredentialRef,
        account_key: str,
        new_secret: str,
        metadata: CredentialMetadata,
        reservation: str | None,
        context: CredentialAuthorizationContext,
        action: Literal["replace", "rotate"],
    ) -> CredentialWriteResult:
        # Both replacement entry points share the same durable claim and handover.
        credential_id, current_version = parse_credential_ref(ref)
        if metadata.version != current_version:
            return CredentialWriteResult(
                outcome="rejected",
                ref=ref,
                reason="credential metadata version does not match its immutable reference",
            )
        if reservation is None:
            new_ref = new_credential_ref(credential_version=current_version + 1)
            operation_id = f"rotate-{credential_id}"
        else:
            destination, operation_id = self._claim_reservation(reservation, context, action, ref)
            if destination is None:
                raise ValueError("missing credential destination")
            new_ref = destination
        new_credential_id, new_version = parse_credential_ref(new_ref)
        if (
            new_version != current_version + 1
            or new_credential_id == credential_id
            or self._known_destination(account_key, new_credential_id)
        ):
            return CredentialWriteResult("conflict")
        new_target = f"trishul:{account_key}:{new_credential_id}"

        # Prevent concurrent rotation conflicts: check for existing staged rotation
        existing = self._metadata.get_operation(operation_id=operation_id)
        if existing is not None and not existing.is_terminal:
            return CredentialWriteResult(
                outcome="conflict",
                ref=ref,
                version=current_version,
                operation_id=operation_id,
                reason="rotation already in progress for this credential",
            )

        new_metadata = CredentialMetadata(
            schema_version=1,
            ref=new_ref,
            purpose=metadata.purpose,
            provider=metadata.provider,
            account_key=account_key,
            created_at=_utc_now(),
            version=current_version + 1,
            authorization_scope=metadata.authorization_scope,
            notes=metadata.notes,
        )

        pending = _PendingRotation(
            operation_id=operation_id,
            old_ref=ref,
            new_ref=new_ref,
            account_key=account_key,
            new_metadata=new_metadata,
            staged_at=_utc_now(),
        )

        intent_record = CredentialOperationRecord(
            schema_version=1,
            operation_id=operation_id,
            kind="rotate",
            ref=ref,
            new_ref=new_ref,
            account_key=account_key,
            purpose=metadata.purpose,
            status="staged",
            rotation_phase="staged",
            version=current_version + 1,
            created_at=_utc_now(),
            updated_at=_utc_now(),
        )
        try:
            self._metadata.record_operation(record=intent_record)
        except ValueError, sqlite3.IntegrityError:
            return CredentialWriteResult(
                outcome="conflict",
                ref=ref,
                operation_id=operation_id,
                reason="credential mutation already claimed",
            )
        self._rotations[operation_id] = pending

        try:
            ok = self._provider.create(target=new_target, secret=new_secret, attributes={})
        except OSError:
            pending.rolled_back = True
            self._metadata.update_operation(
                operation_id=operation_id,
                status="provider_failed",
                error_reason="provider write failed for new credential; rotation interrupted",
            )
            return CredentialWriteResult(
                outcome="uncertain",
                ref=new_ref,
                version=current_version + 1,
                operation_id=operation_id,
                reason="provider write failed for new credential; rotation interrupted",
            )
        if not ok:
            pending.rolled_back = True
            self._metadata.update_operation(
                operation_id=operation_id,
                status="unavailable",
                error_reason="credential provider unavailable for new credential",
            )
            return CredentialWriteResult(
                outcome="unavailable",
                ref=new_ref,
                version=current_version + 1,
                operation_id=operation_id,
                reason="credential provider unavailable for new credential",
            )

        # New secret written successfully; persist staged metadata
        try:
            self._metadata.put(metadata=new_metadata)
        except Exception:
            pending.rolled_back = True
            self._metadata.update_operation(
                operation_id=operation_id,
                status="uncertain",
                error_reason="provider succeeded but metadata persistence failed",
            )
            return CredentialWriteResult(
                outcome="uncertain",
                ref=new_ref,
                version=current_version + 1,
                operation_id=operation_id,
                reason="provider wrote secret but metadata persistence failed",
            )

        self._metadata.update_operation(
            operation_id=operation_id,
            status="staged",
            error_reason=None,
            rotation_phase="staged",
        )
        return CredentialWriteResult(
            outcome="success",
            ref=new_ref,
            version=current_version + 1,
            operation_id=operation_id,
            reason="new credential staged; call confirm_rotation to complete handover",
        )

    # -- confirm rotation -----------------------------------------------------

    def confirm_rotation(
        self,
        *,
        operation_id: str,
        account_key: str,
        authorization_context: CredentialAuthorizationContext,
        handover_evidence: RotationHandoverEvidence,
        _reservation: str | None = None,
    ) -> CredentialWriteResult:
        """Complete a staged rotation with authoritative handover evidence.

        Requires RotationHandoverEvidence bound to the original operation
        identity, exact credential versions, account identity, required
        permissions, consumer handover confirmation, and preservation of
        protective obligations.  Does not trust caller-supplied flags alone.

        Retains the old credential when safe handover cannot be established.
        """
        with self._lock:
            pending = self._rotations.get(operation_id)
            if pending is None:
                return CredentialWriteResult(
                    outcome="not_found",
                    reason="no staged rotation for this operation",
                )
            if pending.account_key != account_key:
                return CredentialWriteResult(
                    outcome="rejected",
                    reason="account key does not match rotation ownership",
                )
            if pending.confirmed or pending.rolled_back:
                return CredentialWriteResult(
                    outcome="rejected",
                    reason="rotation already confirmed or rolled back",
                )

            # Verify authorization context through trusted verifier
            capability = CredentialOperationCapability(
                schema_version=1,
                module=authorization_context.module,
                operation=f"confirm_rotate_{pending.new_metadata.purpose}",
                is_execution=False,
            )
            self._verify_authorization(
                context=authorization_context,
                account_key=account_key,
                purpose=pending.new_metadata.purpose,
                capability=capability,
            )

            if _reservation is not None:
                destination, _ = self._claim_reservation(
                    _reservation,
                    authorization_context,
                    "confirm_rotate",
                    pending.old_ref,
                    operation_id,
                    handover_evidence,
                )
                if destination != pending.new_ref:
                    raise ValueError("confirmation destination does not match the reservation")
            elif operation_id.startswith("dm3-"):
                raise ValueError("correlated confirmation requires a reservation")
            if parse_credential_ref(pending.old_ref)[0] == parse_credential_ref(pending.new_ref)[0]:
                raise ValueError("confirmation requires distinct provider destinations")

            # Validate handover evidence through the trusted protection
            # authority.  Caller-supplied booleans alone never authorize
            # rotation completion; the evidence must be genuinely issued,
            # fresh, unrevoked, and bound to the exact operation parameters.
            # The verifier module must also match the authorization context
            # module to prevent cross-module handover evidence.
            if handover_evidence.verifier_module != authorization_context.module:
                return CredentialWriteResult(
                    outcome="rejected",
                    ref=pending.new_ref,
                    version=pending.new_metadata.version,
                    operation_id=operation_id,
                    reason="handover evidence verifier module does not match authorization context module",
                )
            try:
                self._protection_authority.verify_handover_evidence(
                    evidence=handover_evidence,
                    operation_id=operation_id,
                    old_ref=pending.old_ref,
                    new_ref=pending.new_ref,
                    account_key=account_key,
                )
            except ValueError as exc:
                return CredentialWriteResult(
                    outcome="rejected",
                    ref=pending.new_ref,
                    reason=str(exc),
                )
            # Verify replacement availability by actually reading from the
            # provider, not by trusting a caller-supplied boolean.
            new_credential_id, _ = parse_credential_ref(pending.new_ref)
            new_target = f"trishul:{account_key}:{new_credential_id}"
            try:
                replacement_present = self._provider.read(target=new_target) is not None
            except OSError:
                replacement_present = False
            if not replacement_present:
                return CredentialWriteResult(
                    outcome="rejected",
                    ref=pending.new_ref,
                    version=pending.new_metadata.version,
                    operation_id=operation_id,
                    reason="replacement credential not resolvable from provider; safe handover cannot be established",
                )

            # Confirm protection: old credential still resolvable until handover
            old_credential_id, _ = parse_credential_ref(pending.old_ref)
            old_target = f"trishul:{account_key}:{old_credential_id}"
            try:
                old_readable = self._provider.read(target=old_target) is not None
            except OSError:
                old_readable = False
            if not old_readable:
                return CredentialWriteResult(
                    outcome="rejected",
                    ref=pending.new_ref,
                    version=pending.new_metadata.version,
                    operation_id=operation_id,
                    reason="old credential no longer available; safe handover cannot be established",
                )

            old_metadata = self._metadata.get(ref=pending.old_ref)
            new_metadata = self._metadata.get(ref=pending.new_ref)
            if (
                old_metadata is None
                or new_metadata is None
                or old_metadata.is_revoked
                or new_metadata.is_revoked
                or new_metadata.version != pending.new_metadata.version
                or old_metadata.account_key != account_key
                or new_metadata.account_key != account_key
            ):
                return CredentialWriteResult(
                    outcome="rejected",
                    ref=pending.new_ref,
                    reason="live credential metadata is missing, revoked or mismatched",
                )
            if _reservation is not None:
                if not isinstance(self._metadata, SQLiteCredentialMetadataStore):
                    raise ValueError("correlated confirmation requires durable credential metadata")
                claimed = self._metadata.claim_correlated_confirmation(
                    operation_id=operation_id, receipt_id=_reservation
                )
            else:
                claimed = self._metadata.claim_confirmation(operation_id=operation_id)
            if not claimed:
                return CredentialWriteResult(
                    outcome="uncertain",
                    ref=pending.new_ref,
                    operation_id=operation_id,
                    reason="confirmation already attempted; reconcile original effect",
                )

            # Retire old: delete old secret from provider
            try:
                delete_ok = self._provider.delete(target=old_target)
            except OSError:
                return CredentialWriteResult(
                    outcome="uncertain",
                    ref=pending.new_ref,
                    version=pending.new_metadata.version,
                    operation_id=operation_id,
                    reason="old credential deletion uncertain; rotation retention advised",
                )
            if not delete_ok:
                return CredentialWriteResult(
                    outcome="uncertain",
                    ref=pending.new_ref,
                    version=pending.new_metadata.version,
                    operation_id=operation_id,
                    reason="old credential not found in provider; safe handover cannot be established",
                )

            # Mark old metadata revoked (audit history preserved)
            old_metadata = self._metadata.get(ref=pending.old_ref)
            if old_metadata is not None:
                revoked = CredentialMetadata(
                    schema_version=1,
                    ref=old_metadata.ref,
                    purpose=old_metadata.purpose,
                    provider=old_metadata.provider,
                    account_key=old_metadata.account_key,
                    created_at=old_metadata.created_at,
                    rotated_at=old_metadata.rotated_at,
                    revoked_at=_utc_now(),
                    version=old_metadata.version,
                    authorization_scope=old_metadata.authorization_scope,
                    notes=old_metadata.notes,
                )
                self._metadata.put(metadata=revoked)

            pending.confirmed = True
            self._metadata.update_operation(
                operation_id=operation_id,
                status="confirmed",
                error_reason=None,
                rotation_phase="confirmed",
            )
            return CredentialWriteResult(
                outcome="success",
                ref=pending.new_ref,
                version=pending.new_metadata.version,
                operation_id=operation_id,
            )

    # -- revoke ---------------------------------------------------------------

    def revoke_credential(
        self,
        *,
        ref: CredentialRef,
        account_key: str,
        authorization_context: CredentialAuthorizationContext,
        revocation_evidence: CredentialRevocationEvidence | None = None,
        _reservation: str | None = None,
    ) -> CredentialWriteResult:
        """Revoke a credential reference.

        Rejected if unresolved protective obligations depend on it without
        authoritative protection evidence, or if safe handover cannot be
        established.  Never deletes the only usable credential needed to
        manage existing exposure.
        """
        metadata = self._metadata.get(ref=ref)
        if metadata is None:
            return CredentialWriteResult(
                outcome="not_found",
                ref=ref,
                reason="no metadata for this credential reference",
            )
        if metadata.account_key != account_key:
            return CredentialWriteResult(
                outcome="rejected",
                ref=ref,
                reason="account key does not match credential ownership",
            )

        capability = CredentialOperationCapability(
            schema_version=1,
            module=authorization_context.module,
            operation=f"revoke_{metadata.purpose}",
            is_execution=False,
        )
        self._verify_authorization(
            context=authorization_context,
            account_key=account_key,
            purpose=metadata.purpose,
            capability=capability,
        )

        credential_id, _ = parse_credential_ref(ref)
        target = f"trishul:{account_key}:{credential_id}"
        protection_operation = f"revoke-{credential_id}"
        operation_id = protection_operation
        if _reservation is not None:
            _, operation_id = self._claim_reservation(
                _reservation, authorization_context, "revoke", ref, proof=revocation_evidence
            )

        # Revocation always requires independently issued, fresh,
        # operation-bound authoritative protection evidence.  Caller-created
        # evidence, stale evidence, or evidence from a foreign authority is
        # rejected.  Never trusts the unresolved_protection flag alone.
        if revocation_evidence is None:
            return CredentialWriteResult(
                outcome="rejected",
                ref=ref,
                version=metadata.version,
                reason="authoritative protection evidence required for credential revocation",
            )
        if revocation_evidence.verifier_module != authorization_context.module:
            return CredentialWriteResult(
                outcome="rejected",
                ref=ref,
                reason="revocation verifier module does not match authorized consumer",
            )
        try:
            self._protection_authority.verify_revocation_evidence(
                evidence=revocation_evidence,
                operation_id=protection_operation,
                ref=ref,
                account_key=account_key,
                purpose=metadata.purpose,
            )
        except ValueError as exc:
            return CredentialWriteResult(
                outcome="rejected",
                ref=ref,
                version=metadata.version,
                operation_id=operation_id,
                reason=str(exc),
            )

        intent_record = CredentialOperationRecord(
            schema_version=1,
            operation_id=operation_id,
            kind="revoke",
            ref=ref,
            account_key=account_key,
            purpose=metadata.purpose,
            status="staged",
            version=metadata.version,
            created_at=_utc_now(),
            updated_at=_utc_now(),
        )
        try:
            self._metadata.record_operation(record=intent_record)
        except ValueError, sqlite3.IntegrityError:
            return CredentialWriteResult(
                outcome="conflict",
                ref=ref,
                reason="credential mutation already claimed; retention required",
            )

        try:
            delete_ok = self._provider.delete(target=target)
        except OSError:
            self._metadata.update_operation(
                operation_id=operation_id,
                status="provider_failed",
                error_reason="provider delete failed; credential may still be usable",
            )
            return CredentialWriteResult(
                outcome="uncertain",
                ref=ref,
                version=metadata.version,
                operation_id=operation_id,
                reason="provider delete failed; credential may still be usable",
            )
        if not delete_ok:
            self._metadata.update_operation(
                operation_id=operation_id,
                status="not_found",
                error_reason="secret not present in credential provider",
            )
            return CredentialWriteResult(
                outcome="not_found",
                ref=ref,
                version=metadata.version,
                operation_id=operation_id,
                reason="secret not present in credential provider",
            )

        revoked = CredentialMetadata(
            schema_version=1,
            ref=metadata.ref,
            purpose=metadata.purpose,
            provider=metadata.provider,
            account_key=account_key,
            created_at=metadata.created_at,
            rotated_at=metadata.rotated_at,
            revoked_at=_utc_now(),
            version=metadata.version,
            authorization_scope=metadata.authorization_scope,
            notes=metadata.notes,
        )
        self._metadata.put(metadata=revoked)
        self._metadata.update_operation(
            operation_id=operation_id,
            status="success",
            error_reason=None,
        )
        return CredentialWriteResult(
            outcome="success",
            ref=ref,
            version=metadata.version,
            operation_id=operation_id,
        )

    # -- verify ---------------------------------------------------------------

    def verify_credential(
        self,
        *,
        ref: CredentialRef,
        account_key: str,
        purpose: CredentialPurpose,
        authorization_context: CredentialAuthorizationContext,
    ) -> CredentialWriteResult:
        """Connection verification without returning the secret.

        Verification is not authorization to trade.
        """
        metadata = self._metadata.get(ref=ref)
        if metadata is None:
            return CredentialWriteResult(
                outcome="not_found",
                ref=ref,
                reason="no metadata for this credential reference",
            )
        if metadata.account_key != account_key:
            return CredentialWriteResult(
                outcome="rejected",
                ref=ref,
                reason="account key does not match credential ownership",
            )
        if metadata.is_revoked:
            return CredentialWriteResult(
                outcome="rejected",
                ref=ref,
                reason="credential reference is revoked",
            )
        if metadata.purpose != purpose:
            return CredentialWriteResult(
                outcome="rejected",
                ref=ref,
                reason="credential purpose does not match requested purpose",
            )

        capability = CredentialOperationCapability(
            schema_version=1,
            module=authorization_context.module,
            operation=f"verify_{purpose}",
            is_execution=False,
        )
        self._verify_authorization(
            context=authorization_context,
            account_key=account_key,
            purpose=purpose,
            capability=capability,
        )

        credential_id, _ = parse_credential_ref(ref)
        target = f"trishul:{account_key}:{credential_id}"
        try:
            present = self._provider.read(target=target) is not None
        except OSError:
            return CredentialWriteResult(
                outcome="uncertain",
                ref=ref,
                version=metadata.version,
                reason="provider read uncertain; verification incomplete",
            )
        if not present:
            return CredentialWriteResult(
                outcome="not_found",
                ref=ref,
                version=metadata.version,
                reason="credential secret not present in provider",
            )
        return CredentialWriteResult(
            outcome="success",
            ref=ref,
            version=metadata.version,
        )

    # -- reconcile interrupted rotation --------------------------------------

    def reconcile_interrupted_rotation(
        self,
        *,
        operation_id: str,
        account_key: str,
    ) -> CredentialWriteResult:
        """Reconcile an interrupted credential rotation after restart.

        Inspects durable operation metadata and either completes, rolls
        forward, or safely retains the unresolved state.  Both old and new
        versions are retained until the owner decides.
        """
        with self._lock:
            pending = self._rotations.get(operation_id)
            if pending is None:
                # Reconstruct from the durable operation log so that a process
                # restart (new service instance backed by the same store) can
                # still reconcile an interrupted rotation instead of reporting
                # uncertainty solely because in-memory state is gone.
                op = self._metadata.get_operation(operation_id=operation_id)
                if op is None:
                    return CredentialWriteResult(
                        outcome="not_found",
                        reason="no rotation operation for this identity",
                    )
                if op.kind != "rotate" or op.ref is None or op.new_ref is None:
                    return CredentialWriteResult(
                        outcome="not_found",
                        reason="no rotation operation for this identity",
                    )
                if op.account_key != account_key:
                    return CredentialWriteResult(
                        outcome="rejected", reason="rotation ownership mismatch"
                    )
                # Terminal statuses are decidable directly from the durable
                # record without reconstructing in-memory state.
                if op.status == "confirmed":
                    return CredentialWriteResult(
                        outcome="success",
                        ref=op.new_ref,
                        version=op.version,
                        operation_id=operation_id,
                        reason="rotation already confirmed",
                    )
                if op.status == "rolled_back":
                    return CredentialWriteResult(
                        outcome="rejected",
                        reason="rotation already rolled back",
                    )
                self._reconstruct_rotations_from_store()
                pending = self._rotations.get(operation_id)
                if pending is None:
                    return CredentialWriteResult(
                        outcome="uncertain",
                        ref=op.new_ref,
                        version=op.version,
                        operation_id=operation_id,
                        reason="operation record exists without reconstructable rotation state",
                    )
            if pending.account_key != account_key:
                return CredentialWriteResult(
                    outcome="rejected",
                    reason="account key does not match rotation ownership",
                )
            if pending.confirmed:
                return CredentialWriteResult(
                    outcome="success",
                    ref=pending.new_ref,
                    version=pending.new_metadata.version,
                    operation_id=operation_id,
                    reason="rotation already confirmed",
                )
            if pending.rolled_back:
                return CredentialWriteResult(
                    outcome="rejected",
                    reason="rotation already rolled back",
                )
            # Reconcile: new secret was written but handover not confirmed.
            # Retain both old and new; do not delete either automatically.
            # The unresolved state is preserved for owner decision.
            return CredentialWriteResult(
                outcome="uncertain",
                ref=pending.new_ref,
                version=pending.new_metadata.version,
                operation_id=operation_id,
                reason="rotation interrupted; both versions retained, handover unconfirmed",
            )


__all__ = [
    "SyntheticAuthorizationVerifier",
    "SyntheticCredentialService",
]
