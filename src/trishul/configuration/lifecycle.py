"""Configuration lifecycle state machine and transitions.

Manages the lifecycle of ConfigRecord instances: drafting, validation,
approval, application, rollback and recovery.  All transitions are validated
against the legal transition matrix.  Application intent is persisted before
calling an authorized delegate; applied status requires authoritative
confirmation.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from pydantic import TypeAdapter

from trishul.contracts.config_management import (
    AccountConfigPayload,
    ApplicationConfirmation,
    ApplicationIntent,
    ApprovalEvidence,
    ConfigAuditEntry,
    ConfigPayload,
    ConfigRecord,
    ConfigState,
    CredentialConfigPayload,
    SyntheticApplicationDelegate,
    SyntheticApprovalAuthority,
    is_legal_transition,
)
from trishul.contracts.types import UtcTime


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ConfigurationLifecycle:
    """State machine for configuration records.

    Responsibilities:
    - Validate state transitions against LEGAL_TRANSITIONS
    - Create immutable audit entries for each transition
    - Track desired_version vs applied_version separately
    - Persist application intent before delegate invocation
    - Reconcile unknown application outcomes
    - Produce rollback as a new validated+authorized version
    """

    def __init__(
        self,
        *,
        actor: str,
        approval_authority: SyntheticApprovalAuthority | None = None,
        application_delegate: SyntheticApplicationDelegate | None = None,
    ) -> None:
        self._actor = actor
        self._approval_authority = approval_authority or SyntheticApprovalAuthority(
            authority_id=actor
        )
        self._application_delegate = application_delegate or SyntheticApplicationDelegate()

    # -- record creation ---------------------------------------------------

    def create_draft(
        self,
        *,
        config_id: str,
        account_key: str | None,
        module: str,
        payload: ConfigPayload,
        operation_id: str,
        expected_version: int = 0,
        requires_approval: bool = False,
        restart_required: bool = False,
        at: UtcTime | None = None,
    ) -> ConfigRecord:
        payload = self._validate_payload(payload, account_key=account_key)
        now = at if at is not None else _utc_now()
        entry = ConfigAuditEntry(
            entry_id=f"audit-{config_id}-1",
            operation_id=operation_id,
            from_state=None,
            to_state="draft",
            actor=self._actor,
            reason="configuration draft created",
            at=now,
            payload_digest=self._digest(payload),
            approval_required=requires_approval,
            approval_granted=False,
        )
        return ConfigRecord(
            schema_version=1,
            config_id=config_id,
            account_key=account_key,
            module=module,
            desired_version=1,
            applied_version=0,
            state="draft",
            payload=payload,
            operation_id=operation_id,
            expected_version=expected_version,
            audit=(entry,),
            created_at=now,
            updated_at=now,
            requires_approval=requires_approval,
            restart_required=restart_required,
        )

    # -- transitions -------------------------------------------------------

    def _transition(
        self,
        record: ConfigRecord,
        *,
        to_state: ConfigState,
        reason: str,
        operation_id: str,
        at: UtcTime | None = None,
        approval_evidence: ApprovalEvidence | None = None,
        application_confirmation: ApplicationConfirmation | None = None,
        payload: ConfigPayload | None = None,
        desired_version: int | None = None,
        applied_version: int | None = None,
        restart_required: bool | None = None,
        reconciliation_required: bool | None = None,
        rollback_version: int | None = None,
    ) -> ConfigRecord:
        if not is_legal_transition(record.state, to_state):
            raise ValueError(
                f"illegal transition {record.state} -> {to_state} for config {record.config_id}"
            )
        # One policy owns every public helper and the store's generic transition.
        # The legal graph describes candidates; it never grants authority.
        intent = record.application_intent
        legacy_effect = intent is None and (
            record.state == "application_failed"
            or any(e.to_state == "applying" for e in record.audit)
        )
        unresolved = (
            legacy_effect
            or (intent is not None and intent.outcome == "unknown")
            or record.state in {"applying", "application_outcome_unknown"}
        )
        completing = to_state in {"applied", "rolled_back", "application_failed"}
        if unresolved and not completing and to_state != "application_outcome_unknown":
            raise ValueError(
                "cannot transition from application_outcome_unknown or applying: unknown effect requires authoritative reconciliation"
            )
        if reconciliation_required is False and unresolved and not completing:
            raise ValueError("cannot clear unresolved application reconciliation")
        new_version = record.desired_version if desired_version is None else desired_version
        new_payload = record.payload if payload is None else payload
        new_payload = self._validate_payload(new_payload, account_key=record.account_key)
        if type(new_payload) is not type(record.payload):
            raise ValueError("configuration payload type cannot change")
        if isinstance(record.payload, AccountConfigPayload) and isinstance(
            new_payload, AccountConfigPayload
        ):
            identity_fields = (
                "account_number",
                "login_id",
                "broker",
                "platform",
                "server",
                "environment",
            )
            if any(
                getattr(new_payload, key) != getattr(record.payload, key) for key in identity_fields
            ):
                raise ValueError("account identity is immutable; re-onboarding is required")
        version_change = new_version != record.desired_version
        preparing_rollback = record.state == "rollback_pending" and to_state == "approved"
        if version_change:
            if unresolved or new_version != record.desired_version + 1:
                raise ValueError(
                    "new version must be the next version with no unresolved application"
                )
            if to_state != "superseded" and not preparing_rollback:
                raise ValueError(
                    "new versions require supersede or authorized rollback preparation"
                )
        elif new_payload != record.payload:
            raise ValueError("same-version payload change rejected; payload history is immutable")
        if to_state == "superseded" and not version_change:
            raise ValueError("supersede requires a new payload version")
        if rollback_version is not None and not preparing_rollback:
            raise ValueError("rollback identity can only be established by authorized preparation")
        if preparing_rollback:
            if not version_change or new_payload != record.payload:
                raise ValueError("rollback requires a new version of current validated payload")
            if isinstance(new_payload, CredentialConfigPayload) or (
                isinstance(new_payload, AccountConfigPayload) and new_payload.execution_enabled
            ):
                raise ValueError(
                    "rollback credential validity or current execution permissions cannot be established by DM-1/DM-2"
                )
            rollback_version = new_version
        approved_evidence = record.approval_evidence
        if version_change:
            approved_evidence = None
        if to_state == "approved":
            if record.requires_approval or preparing_rollback or approval_evidence is not None:
                if approval_evidence is None:
                    raise ValueError("transition to approved requires valid approval evidence")
                self._approval_authority.verify(
                    evidence=approval_evidence,
                    config_id=record.config_id,
                    version=new_version,
                    payload_digest=self._digest(new_payload),
                    account_key=record.account_key,
                    module=record.module,
                    operation_id=operation_id,
                )
            approved_evidence = approval_evidence
        if to_state == "applying":
            if unresolved or record.state not in {
                "approved",
                "application_failed",
                "restart_required",
            }:
                raise ValueError("application cannot start while an outcome is unresolved")
            if record.state == "application_failed" and (
                intent is None or intent.outcome not in {"rejected", "not_applied"}
            ):
                raise ValueError(
                    "retry requires verified rejection or proven non-application of the original intent"
                )
            if intent is not None and intent.outcome == "applied" and intent.version == new_version:
                raise ValueError(
                    "this exact version is already applied; no duplicate external application"
                )
            if record.requires_approval or record.rollback_version is not None:
                if approved_evidence is None:
                    raise ValueError("application requires current exact-version approval evidence")
                self._approval_authority.verify(
                    evidence=approved_evidence,
                    config_id=record.config_id,
                    version=new_version,
                    payload_digest=self._digest(new_payload),
                    account_key=record.account_key,
                    module=record.module,
                    operation_id=approved_evidence.operation_id,
                )
            if record.module != self._application_delegate.delegate_id:
                raise ValueError("module does not match the authorized application delegate")
            intent = ApplicationIntent(
                operation_id=operation_id,
                config_id=record.config_id,
                version=new_version,
                payload_digest=self._digest(new_payload),
                delegate=record.module,
                authority=self._application_delegate.instance_id,
            )
        if completing:
            if intent is None or intent.outcome != "unknown" or not unresolved:
                raise ValueError("completion requires the original unresolved application intent")
            if application_confirmation is None:
                raise ValueError(
                    "completion requires valid application confirmation from the authoritative delegate"
                )
            if applied_version is not None and applied_version != application_confirmation.version:
                raise ValueError("applied_version does not match confirmation version")
            if application_confirmation.config_id != intent.config_id:
                raise ValueError(
                    "application confirmation config identity does not match original configuration"
                )
            if application_confirmation.version != intent.version:
                raise ValueError("confirmation version does not match the current desired version")
            if application_confirmation.operation_id != intent.operation_id:
                raise ValueError(
                    "confirmation operation identity does not match the original application operation"
                )
            if (
                intent.config_id != record.config_id
                or intent.version != new_version
                or intent.payload_digest != self._digest(new_payload)
                or intent.delegate != record.module
                or intent.authority != self._application_delegate.instance_id
            ):
                raise ValueError("original application identity does not match exact configuration")
            self._application_delegate.verify(
                confirmation=application_confirmation,
                config_id=intent.config_id,
                version=intent.version,
                payload_digest=intent.payload_digest,
                delegate=intent.delegate,
                operation_id=intent.operation_id,
            )
            if to_state == "application_failed":
                if application_confirmation.outcome not in {"rejected", "not_applied"}:
                    raise ValueError(
                        "definitive failure requires rejection or proven non-application"
                    )
                if applied_version is not None:
                    raise ValueError("failure cannot change applied_version")
            else:
                if (
                    application_confirmation.outcome != "applied"
                    or applied_version != intent.version
                ):
                    raise ValueError("applied_version requires exact authoritative applied outcome")
                if (to_state == "rolled_back") != (record.rollback_version == intent.version):
                    raise ValueError("rollback completion requires a prepared rollback application")
            intent = intent.model_copy(update={"outcome": application_confirmation.outcome})
            reconciliation_required = False
        elif applied_version is not None:
            raise ValueError("applied_version can only change through authoritative completion")
        if to_state == "application_outcome_unknown":
            if not unresolved:
                raise ValueError("unknown outcome requires an existing unresolved application")
            reconciliation_required = True
        now = at if at is not None else _utc_now()
        index = len(record.audit) + 1
        # Record the evidence authority in the audit entry for traceability.
        # Full evidence validation (binding, expiry, revocation) is performed
        # by the trusted authority/delegate at the entry point (store.transition).
        approver = approval_evidence.authority if approval_evidence is not None else None
        confirmer = (
            application_confirmation.authority if application_confirmation is not None else None
        )
        entry = ConfigAuditEntry(
            entry_id=f"audit-{record.config_id}-{index}",
            operation_id=operation_id,
            from_state=record.state,
            to_state=to_state,
            actor=self._actor,
            reason=reason,
            at=now,
            payload_digest=self._digest(payload if payload is not None else record.payload),
            approval_required=record.requires_approval,
            approval_granted=approval_evidence is not None,
            approver=approver or confirmer,
        )
        return ConfigRecord(
            schema_version=1,
            config_id=record.config_id,
            account_key=record.account_key,
            module=record.module,
            desired_version=desired_version
            if desired_version is not None
            else record.desired_version,
            applied_version=applied_version
            if applied_version is not None
            else record.applied_version,
            state=to_state,
            payload=payload if payload is not None else record.payload,
            operation_id=operation_id,
            expected_version=record.desired_version,
            audit=record.audit + (entry,),
            created_at=record.created_at,
            updated_at=now,
            requires_approval=record.requires_approval,
            restart_required=restart_required
            if restart_required is not None
            else record.restart_required,
            reconciliation_required=reconciliation_required
            if reconciliation_required is not None
            else record.reconciliation_required,
            application_intent=intent,
            approval_evidence=approved_evidence,
            rollback_version=rollback_version
            if rollback_version is not None
            else record.rollback_version,
        )

    def validate(
        self,
        record: ConfigRecord,
        *,
        operation_id: str,
        reason: str = "configuration validated",
        at: UtcTime | None = None,
    ) -> ConfigRecord:
        return self._transition(
            record, to_state="validated", reason=reason, operation_id=operation_id, at=at
        )

    def validation_failed(
        self,
        record: ConfigRecord,
        *,
        operation_id: str,
        reason: str = "configuration validation failed",
        at: UtcTime | None = None,
    ) -> ConfigRecord:
        return self._transition(
            record,
            to_state="validation_failed",
            reason=reason,
            operation_id=operation_id,
            at=at,
        )

    def request_approval(
        self,
        record: ConfigRecord,
        *,
        operation_id: str,
        reason: str = "approval requested",
        at: UtcTime | None = None,
    ) -> ConfigRecord:
        if not record.requires_approval:
            raise ValueError("approval not required for this configuration")
        return self._transition(
            record,
            to_state="awaiting_approval",
            reason=reason,
            operation_id=operation_id,
            at=at,
        )

    def approve(
        self,
        record: ConfigRecord,
        *,
        operation_id: str,
        approval_evidence: ApprovalEvidence | None = None,
        reason: str = "configuration approved",
        at: UtcTime | None = None,
    ) -> ConfigRecord:
        """Approve a configuration.  When approval is required, grants it.

        When approval is required, valid ApprovalEvidence issued by a trusted
        authority must be supplied.  A caller-supplied boolean or arbitrary
        approver string does not establish authorization.

        When approval is not required, transitions directly to approved
        without an approval grant.
        """
        if record.requires_approval:
            if approval_evidence is None:
                raise ValueError("transition to approved requires authorization")
            return self._transition(
                record,
                to_state="approved",
                reason=reason,
                operation_id=operation_id,
                at=at,
                approval_evidence=approval_evidence,
            )
        return self._transition(
            record,
            to_state="approved",
            reason=reason,
            operation_id=operation_id,
            at=at,
            approval_evidence=None,
        )

    def reject(
        self,
        record: ConfigRecord,
        *,
        operation_id: str,
        reason: str = "configuration rejected",
        at: UtcTime | None = None,
    ) -> ConfigRecord:
        return self._transition(
            record, to_state="rejected", reason=reason, operation_id=operation_id, at=at
        )

    def apply_started(
        self,
        record: ConfigRecord,
        *,
        operation_id: str,
        reason: str = "application started",
        at: UtcTime | None = None,
    ) -> ConfigRecord:
        if record.state not in {
            "approved",
            "application_outcome_unknown",
            "restart_required",
            "application_failed",
        }:
            raise ValueError(
                f"application can only start from approved, application_outcome_unknown or restart_required, not {record.state}"
            )
        return self._transition(
            record, to_state="applying", reason=reason, operation_id=operation_id, at=at
        )

    def application_confirmed(
        self,
        record: ConfigRecord,
        *,
        operation_id: str,
        applied_version: int,
        application_confirmation: ApplicationConfirmation | None = None,
        reason: str = "application confirmed by authoritative module",
        at: UtcTime | None = None,
    ) -> ConfigRecord:
        """Mark a configuration as applied only with authoritative confirmation.

        A local record alone cannot prove an external module applied a change.
        Valid ApplicationConfirmation is required for every transition to
        applied; a caller-supplied boolean cannot establish authorization.
        """
        if application_confirmation is None:
            raise ValueError(
                "transition to applied requires valid application confirmation; "
                "caller-supplied flags are not accepted"
            )
        if applied_version != application_confirmation.version:
            raise ValueError(
                f"applied_version {applied_version} does not match confirmation "
                f"version {application_confirmation.version}"
            )
        if applied_version < record.desired_version:
            raise ValueError("applied_version must be >= desired_version")
        return self._transition(
            record,
            to_state="rolled_back" if record.rollback_version == applied_version else "applied",
            reason=reason,
            operation_id=operation_id,
            at=at,
            applied_version=applied_version,
            application_confirmation=application_confirmation,
        )

    def application_failed(
        self,
        record: ConfigRecord,
        *,
        operation_id: str,
        reason: str = "application failed",
        at: UtcTime | None = None,
        application_confirmation: ApplicationConfirmation | None = None,
    ) -> ConfigRecord:
        return self._transition(
            record,
            to_state="application_failed",
            reason=reason,
            operation_id=operation_id,
            at=at,
            application_confirmation=application_confirmation,
        )

    def application_outcome_unknown(
        self,
        record: ConfigRecord,
        *,
        operation_id: str,
        reason: str = "application outcome unknown; reconciliation required",
        at: UtcTime | None = None,
    ) -> ConfigRecord:
        """Mark an unknown outcome.  Does NOT auto-reapply."""
        return self._transition(
            record,
            to_state="application_outcome_unknown",
            reason=reason,
            operation_id=operation_id,
            at=at,
            reconciliation_required=True,
        )

    def restart_required(
        self,
        record: ConfigRecord,
        *,
        operation_id: str,
        reason: str = "restart required before application",
        at: UtcTime | None = None,
    ) -> ConfigRecord:
        return self._transition(
            record, to_state="restart_required", reason=reason, operation_id=operation_id, at=at
        )

    def supersede(
        self,
        record: ConfigRecord,
        *,
        operation_id: str,
        new_payload: ConfigPayload,
        new_desired_version: int,
        reason: str = "configuration superseded by newer version",
        at: UtcTime | None = None,
    ) -> ConfigRecord:
        if record.state != "applied":
            raise ValueError("only applied configurations can be superseded")
        if new_desired_version <= record.desired_version:
            raise ValueError("superseding version must be greater than current desired_version")
        return self._transition(
            record,
            to_state="superseded",
            reason=reason,
            operation_id=operation_id,
            at=at,
            payload=new_payload,
            desired_version=new_desired_version,
        )

    def rollback_pending(
        self,
        record: ConfigRecord,
        *,
        operation_id: str,
        reason: str = "rollback requested",
        at: UtcTime | None = None,
    ) -> ConfigRecord:
        if record.state not in {"applied", "superseded"}:
            raise ValueError("rollback can only be requested from applied or superseded")
        return self._transition(
            record,
            to_state="rollback_pending",
            reason=reason,
            operation_id=operation_id,
            at=at,
            reconciliation_required=True,
        )

    def rollback_completed(
        self,
        record: ConfigRecord,
        *,
        operation_id: str,
        reason: str = "rollback completed as new validated version",
        at: UtcTime | None = None,
        approval_evidence: ApprovalEvidence | None = None,
        desired_version: int | None = None,
    ) -> ConfigRecord:
        """Prepare a new validated and authorized rollback version.

        Never restores obsolete credentials, obsolete permissions or unsafe
        risk settings.  Never reverses broker executions.  Requires valid
        ApprovalEvidence for the new version; the new desired_version must
        be greater than the current one.
        """
        if record.state != "rollback_pending":
            raise ValueError("rollback can only be completed from rollback_pending")
        if approval_evidence is None:
            raise ValueError("rollback to a new version requires valid approval evidence")
        new_version = desired_version if desired_version is not None else record.desired_version + 1
        if new_version <= record.desired_version:
            raise ValueError("rollback version must be greater than current desired_version")
        prepared = self._transition(
            record,
            to_state="approved",
            reason=reason,
            operation_id=operation_id,
            at=at,
            approval_evidence=approval_evidence,
            desired_version=new_version,
            rollback_version=new_version,
        )
        # Reducers have no durable commit boundary and must never invoke an
        # external delegate. The store commits preparation and intent first.
        return prepared

    def conflict(
        self,
        record: ConfigRecord,
        *,
        operation_id: str,
        reason: str = "version conflict",
        at: UtcTime | None = None,
    ) -> ConfigRecord:
        return self._transition(
            record, to_state="conflict", reason=reason, operation_id=operation_id, at=at
        )

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _validate_payload(payload: ConfigPayload, *, account_key: str | None) -> ConfigPayload:
        payload = TypeAdapter(ConfigPayload).validate_python(payload.model_dump())
        if (
            isinstance(payload, AccountConfigPayload)
            and payload.investor_read_only
            and payload.execution_enabled
        ):
            raise ValueError("investor-only accounts must not enable execution")
        if isinstance(payload, CredentialConfigPayload) and payload.account_key != account_key:
            raise ValueError(
                "credential configuration account scope does not match record ownership"
            )
        return payload

    @staticmethod
    def _digest(payload: Any) -> str:
        if hasattr(payload, "model_dump"):
            payload = payload.model_dump()
        if not payload:
            return "0" * 64
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()[:64]


__all__ = ["ConfigurationLifecycle"]
