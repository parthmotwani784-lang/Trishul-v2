"""Named offline adapters over the frozen credential/configuration interfaces."""

import hashlib
import json
import sqlite3
from collections.abc import Callable
from itertools import count
from uuid import uuid4

from trishul.configuration.store import ConfigurationStore
from trishul.contracts.config_management import (
    AccountConfigPayload,
    ApplicationConfirmation,
    ApplicationIntent,
    ConfigPayload,
    ConfigRecord,
    CredentialConfigPayload,
    SyntheticApplicationDelegate,
    SyntheticApprovalAuthority,
)
from trishul.contracts.credential import (
    CredentialAuthorizationContext,
    CredentialOperationCapability,
    CredentialPurpose,
    CredentialRef,
    CredentialRevocationEvidence,
    RotationHandoverEvidence,
)
from trishul.credentials.correlation import CredentialCorrelation
from trishul.credentials.interface import CredentialWriteResult
from trishul.credentials.persistence import CredentialMetadataStore, CredentialOperationRecord
from trishul.credentials.synthetic import (
    Action,
    SyntheticAuthorizationVerifier,
    SyntheticCredentialService,
)

from .commands import Outcome
from .contracts import DTO, AccountInput, ApprovalInput, CredentialInput, NewSecret, VersionInput
from .errors import Denied
from .receipts import Resource

_CORRELATED_ACTIONS: dict[str, Action] = {
    "credentials": "write",
    "rotation-requests": "rotate",
    "replacement-requests": "replace",
    "revocation-requests": "revoke",
    "handover-requests": "confirm_rotate",
}
_RESULT_RESOURCE = {
    "write": "credential",
    "rotate": "credential-operation",
    "replace": "credential-operation",
    "confirm_rotate": "credential",
}


def _etag(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    return '"' + hashlib.sha256(raw).hexdigest() + '"'


def config_view(record: ConfigRecord, handle: str) -> dict[str, object]:
    return {
        "handle": handle,
        "module": record.module,
        "desired_version": record.desired_version,
        "applied_version": record.applied_version,
        "state": record.state,
        "reconciliation_required": record.reconciliation_required,
        "kind": record.payload.type,
        "etag": _etag(record.model_dump(mode="json")),
    }


class Configurations:
    def __init__(
        self,
        store: ConfigurationStore,
        approval: SyntheticApprovalAuthority,
        delegate: SyntheticApplicationDelegate,
        lookup: Callable[[ApplicationIntent], ApplicationConfirmation | None],
        credential_valid: Callable[[CredentialConfigPayload, str], bool] = lambda *_: False,
    ) -> None:
        self._store = store
        self._approval = approval
        self._delegate = delegate
        self._module = delegate.delegate_id
        self._lookup = lookup
        self._credential_valid = credential_valid

    def read(self, item: Resource) -> ConfigRecord:
        record = self._store.get(item.domain_id)
        if record is None or record.account_key != item.account or record.module != item.module:
            raise Denied(404, "resource_not_found")
        return record

    def account_record(self, account: str) -> ConfigRecord | None:
        return next(
            (
                record
                for record in self._store.list_by_account(account)
                if record.module == self._module
                and isinstance(record.payload, AccountConfigPayload)
            ),
            None,
        )

    def revise_account(
        self, item: Resource, *, version: int, alias: str, group: str | None, operation: str
    ) -> Outcome:
        current = self.read(item)
        if current.desired_version != version:
            return Outcome({"code": "stale_version"})
        if (
            not isinstance(current.payload, AccountConfigPayload)
            or current.state != "applied"
            or current.reconciliation_required
        ):
            return Outcome({"code": "account_revision_held"})
        updated = current.payload.model_copy(update={"alias": alias, "account_group": group})
        try:
            revised = self._store.transition(
                item.domain_id,
                to_state="superseded",
                operation_id=operation,
                reason="registered account desired revision",
                expected_version=version,
                desired_version=version + 1,
                payload=updated,
            )
        except sqlite3.IntegrityError as exc:
            if str(exc) != "registry_alias_conflict":
                raise
            return Outcome({"code": "account_identity_or_alias_conflict"})
        except ValueError as exc:
            if "normalized account aliases are globally unique" not in str(exc):
                raise
            return Outcome({"code": "account_identity_or_alias_conflict"})
        return Outcome(config_view(revised, item.handle))

    def draft(
        self,
        account: str,
        module: str,
        payload: AccountInput | CredentialConfigPayload,
        operation: str,
    ) -> Outcome:
        typed: ConfigPayload = (
            AccountConfigPayload.model_validate(payload.model_dump())
            if isinstance(payload, AccountInput)
            else payload
        )
        record = self._store.create_draft(
            config_id=operation,
            account_key=account,
            module=module,
            payload=typed,
            operation_id=operation,
            requires_approval=True,
        )
        item = Resource(uuid4().hex, account, module, "", "configuration", record.config_id)
        return Outcome(config_view(record, item.handle), item)

    def command(self, item: Resource, name: str, dto: DTO, operation: str) -> Outcome:
        record = self.read(item)
        if not isinstance(dto, VersionInput) or dto.desired_version != record.desired_version:
            return Outcome({"code": "stale_version"})
        requires_credential = name in {
            "validation-requests",
            "approval-requests",
            "application-requests",
        } or (name == "approvals" and isinstance(dto, ApprovalInput) and dto.decision == "approve")
        if requires_credential and isinstance(record.payload, CredentialConfigPayload):
            if record.payload.account_key != item.account or not self._credential_valid(
                record.payload, item.module
            ):
                return Outcome({"code": "credential_reference_unusable", "boundary": name})
        if name == "rollback-plans":
            return Outcome(
                {
                    "desired_version": record.desired_version,
                    "proposed_version": record.desired_version + 1,
                    "eligible": (
                        record.state in {"applied", "superseded"}
                        and not record.reconciliation_required
                        and isinstance(record.payload, AccountConfigPayload)
                        and not record.payload.execution_enabled
                    ),
                    "etag": config_view(record, item.handle)["etag"],
                }
            )
        if name == "application-requests":
            if record.module != self._module:
                return Outcome({"code": "capability_unavailable"})
            record = self._store.apply_configuration(
                config_id=record.config_id,
                operation_id=operation,
                delegate=self._module,
                applied_version=record.desired_version,
            )
        elif name == "reconciliation-requests":
            intent = record.application_intent
            proof = self._lookup(intent) if intent is not None else None
            if proof is None or intent is None:
                return Outcome({"code": "original_evidence_unavailable"})
            if record.state not in {"applying", "application_outcome_unknown"} or (
                intent.authority != self._delegate.instance_id
            ):
                return Outcome({"code": "original_evidence_unavailable"})
            try:
                self._delegate.verify(
                    confirmation=proof,
                    config_id=intent.config_id,
                    version=intent.version,
                    payload_digest=intent.payload_digest,
                    delegate=intent.delegate,
                    operation_id=intent.operation_id,
                )
            except ValueError:
                return Outcome({"code": "original_evidence_invalid"})
            record = self._store.reconcile_application(
                config_id=record.config_id,
                operation_id=operation,
                confirmation=proof,
            )
            return Outcome(
                config_view(record, item.handle),
                resolved_application=(intent.operation_id, item.domain_id),
            )
        else:
            record = self._transition(record, name, dto, operation)
        return Outcome(
            config_view(record, item.handle),
            uncertain=record.state == "application_outcome_unknown",
        )

    def _transition(
        self,
        record: ConfigRecord,
        name: str,
        dto: DTO,
        operation: str,
    ) -> ConfigRecord:
        if name == "validation-requests":
            return self._store.transition(
                record.config_id,
                to_state="validated",
                operation_id=operation,
                expected_version=record.desired_version,
                reason="management validation",
            )
        if name == "approval-requests":
            return self._store.transition(
                record.config_id,
                to_state="awaiting_approval",
                operation_id=operation,
                expected_version=record.desired_version,
                reason="management approval request",
            )
        if name != "approvals" or not isinstance(dto, ApprovalInput):
            raise Denied(503, "capability_unavailable")
        proof = None
        if dto.decision == "approve":
            # Frozen evidence verifier binds this canonical JSON digest.
            raw = json.dumps(record.payload.model_dump(), sort_keys=True, separators=(",", ":"))
            proof = self._approval.issue_evidence(
                config_id=record.config_id,
                version=record.desired_version,
                payload_digest=hashlib.sha256(raw.encode()).hexdigest(),
                account_key=record.account_key,
                module=record.module,
                operation_id=operation,
            )
        return self._store.transition(
            record.config_id,
            to_state="approved" if proof else "rejected",
            operation_id=operation,
            expected_version=record.desired_version,
            approval_evidence=proof,
            reason="management review decision",
        )


class Credentials:
    def __init__(
        self,
        service: SyntheticCredentialService,
        metadata: CredentialMetadataStore,
        verifier: SyntheticAuthorizationVerifier,
        correlation: CredentialCorrelation,
        handover: Callable[[CredentialOperationRecord], RotationHandoverEvidence | None],
        revocation: Callable[[Resource], CredentialRevocationEvidence | None],
    ) -> None:
        self._service = service
        self._metadata = metadata
        self._verifier = verifier
        self._correlation = correlation
        self._handover = handover
        self._revocation = revocation
        self._fences = count(1)

    def context(
        self,
        action: str,
        account: str,
        module: str,
        purpose: CredentialPurpose,
    ) -> CredentialAuthorizationContext:
        return self._verifier.issue_context(
            module=module,
            account_key=account,
            purpose=purpose,
            fencing_token=next(self._fences),
            operation=CredentialOperationCapability(
                module=module,
                operation=f"{action}_{purpose}",
                is_execution=False,
            ),
        )

    def read(self, item: Resource) -> dict[str, object]:
        if item.kind == "credential-operation":
            op = self._metadata.get_operation(operation_id=item.domain_id)
            if op is None or op.account_key != item.account or op.purpose != item.purpose:
                raise Denied(404, "resource_not_found")
            return {
                "handle": item.handle,
                "status": op.status,
                "phase": op.rotation_phase,
                "etag": _etag(op.model_dump(mode="json")),
            }
        result = self._service.read_metadata(
            ref=CredentialRef(item.domain_id), account_key=item.account
        )
        meta = result.metadata
        if meta is None or meta.purpose != item.purpose:
            raise Denied(404, "resource_not_found")
        return {
            "handle": item.handle,
            "purpose": meta.purpose,
            "version": meta.version,
            "revoked": meta.is_revoked,
            "etag": _etag(meta.model_dump(mode="json")),
        }

    def reference(self, item: Resource) -> CredentialConfigPayload:
        meta = self._service.read_metadata(
            ref=CredentialRef(item.domain_id),
            account_key=item.account,
        ).metadata
        if meta is None or meta.is_revoked or meta.purpose != item.purpose:
            raise Denied(404, "resource_not_found")
        return CredentialConfigPayload(
            credref=meta.ref, purpose=meta.purpose, provider=meta.provider, account_key=item.account
        )

    def valid_reference(self, payload: CredentialConfigPayload, module: str) -> bool:
        from trishul.contracts.credential import parse_credential_ref

        result = self._service.read_metadata(ref=payload.credref, account_key=payload.account_key)
        metadata = result.metadata
        _, version = parse_credential_ref(payload.credref)
        if (
            metadata is None
            or metadata.is_revoked
            or (
                metadata.ref,
                metadata.account_key,
                metadata.purpose,
                metadata.provider,
                metadata.version,
            )
            != (payload.credref, payload.account_key, payload.purpose, payload.provider, version)
        ):
            return False
        verified = self._service.verify_credential(
            ref=payload.credref,
            account_key=payload.account_key,
            purpose=payload.purpose,
            authorization_context=self.context(
                "verify", payload.account_key, module, payload.purpose
            ),
        )
        return (
            verified.is_success and verified.ref == payload.credref and verified.version == version
        )

    @staticmethod
    def _outcome(
        result: CredentialWriteResult,
        account: str,
        module: str,
        purpose: str,
        *,
        resource_kind: str | None = None,
    ) -> Outcome:
        domain_id = result.operation_id if resource_kind == "credential-operation" else result.ref
        resource = (
            Resource(uuid4().hex, account, module, purpose, resource_kind, domain_id)
            if resource_kind and domain_id and result.is_success
            else None
        )
        view: dict[str, object] = {"status": result.outcome, "version": result.version}
        if resource:
            view["handle"] = resource.handle
        return Outcome(view, resource, uncertain=result.is_uncertain)

    def write(self, account: str, module: str, dto: CredentialInput, operation: str) -> Outcome:
        result = self._correlation.execute(
            operation,
            self.context("write", account, module, dto.purpose),
            "write",
            secret=dto.secret.get_secret_value(),
        )
        return self._outcome(result, account, module, dto.purpose, resource_kind="credential")

    def recover(
        self,
        operation: str,
        account: str,
        module: str,
        purpose: str,
        kind: str,
    ) -> Outcome | None:
        action = _CORRELATED_ACTIONS.get(kind)
        if action is None:
            return None
        result = self._correlation.reconcile(
            operation,
            issuer=module,
            account=account,
            purpose=purpose,
            action=action,
        )
        if result is None:
            return None
        return self._outcome(
            result, account, module, purpose, resource_kind=_RESULT_RESOURCE.get(action)
        )

    def command(self, item: Resource, name: str, dto: DTO, operation: str) -> Outcome:
        if item.kind == "credential-operation":
            return self._operation(item, name, operation)
        meta = self.reference(item)
        ref, purpose = meta.credref, meta.purpose
        if name == "verification-requests":
            result = self._service.verify_credential(
                ref=ref,
                account_key=item.account,
                purpose=purpose,
                authorization_context=self.context("verify", item.account, item.module, purpose),
            )
            return self._outcome(result, item.account, item.module, purpose)
        action = _CORRELATED_ACTIONS[name]
        context = self.context(action, item.account, item.module, purpose)
        if action == "revoke":
            revoke_proof = self._revocation(item)
            if revoke_proof is None:
                return Outcome({"code": "capability_unavailable"})
            result = self._correlation.execute(
                operation,
                context,
                action,
                original=ref,
                protection=revoke_proof,
            )
        elif isinstance(dto, NewSecret):
            result = self._correlation.execute(
                operation,
                context,
                action,
                original=ref,
                secret=dto.new_secret.get_secret_value(),
            )
        else:
            raise Denied(422, "invalid_input")
        return self._outcome(
            result,
            item.account,
            item.module,
            purpose,
            resource_kind=_RESULT_RESOURCE.get(action),
        )

    def _operation(self, item: Resource, name: str, operation: str) -> Outcome:
        self.read(item)
        op = self._metadata.get_operation(operation_id=item.domain_id)
        if op is None or op.purpose is None:
            raise Denied(404, "resource_not_found")
        if name == "recovery-inspections":
            result = self._service.reconcile_interrupted_rotation(
                operation_id=item.domain_id,
                account_key=item.account,
            )
        else:
            proof = self._handover(op)
            if proof is None or op.ref is None:
                return Outcome({"code": "capability_unavailable"})
            result = self._correlation.execute(
                operation,
                self.context("confirm_rotate", item.account, item.module, op.purpose),
                "confirm_rotate",
                original=op.ref,
                rotation=item.domain_id,
                handover=proof,
            )
        return self._outcome(
            result,
            item.account,
            item.module,
            op.purpose,
            resource_kind="credential" if name == "handover-requests" else None,
        )
