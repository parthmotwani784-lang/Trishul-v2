"""Trusted offline reservations and redacted, lookup-only credential evidence."""

import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import Field

from trishul.contracts.credential import (
    CredentialAuthorizationContext,
    CredentialAuthorizationVerifier,
    CredentialOperationCapability,
    CredentialPurpose,
    CredentialRef,
    CredentialRevocationEvidence,
    RotationHandoverEvidence,
    new_credential_ref,
    parse_credential_ref,
)
from trishul.contracts.types import Contract
from trishul.credentials.interface import CredentialOutcome, CredentialWriteResult
from trishul.credentials.persistence import SQLiteCredentialMetadataStore
from trishul.credentials.synthetic import Action, ProtectionProof, SyntheticCredentialService


class CredentialReservation(Contract):
    schema_version: Literal[1] = 1
    identity: str
    issuer: str
    account: str
    purpose: CredentialPurpose
    action: Action
    original: CredentialRef | None
    expected_version: int | None
    destination: CredentialRef | None
    domain_id: str
    protection_authority: str | None
    protection_evidence: str | None
    context_digest: str | None = Field(default=None, exclude_if=lambda value: value is None)


class CredentialEvidence(Contract):
    schema_version: Literal[1] = 1
    outcome: CredentialOutcome
    ref: CredentialRef | None
    version: int | None
    domain_id: str | None

    def result(self) -> CredentialWriteResult:
        return CredentialWriteResult(
            self.outcome, ref=self.ref, version=self.version, operation_id=self.domain_id
        )


class CredentialCorrelation:
    """Own the reservation ledger and the only correlated synthetic effect entry point."""

    def __init__(
        self,
        path: Path,
        metadata: SQLiteCredentialMetadataStore,
        verifier: CredentialAuthorizationVerifier,
        service: SyntheticCredentialService,
    ) -> None:
        self._path = path
        self._metadata = metadata
        self._verifier = verifier
        self._service = service
        with closing(self._connect()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                """CREATE TABLE IF NOT EXISTS credential_reservation (
                identity TEXT PRIMARY KEY, handover_domain TEXT,
                binding TEXT NOT NULL, evidence TEXT)"""
            )
            db.execute(
                """CREATE UNIQUE INDEX IF NOT EXISTS credential_reservation_open
                ON credential_reservation(handover_domain)
                WHERE evidence IS NULL OR json_extract(evidence,'$.outcome')='success'"""
            )
            db.execute(
                """CREATE TABLE IF NOT EXISTS credential_reservation_dispatched (
                identity TEXT PRIMARY KEY)"""
            )
        service._bind_reservation_authority(self._claim_dispatch)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._path, timeout=2)
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _row(self, identity: str) -> tuple[CredentialReservation, CredentialEvidence | None] | None:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT binding,evidence FROM credential_reservation WHERE identity=?", (identity,)
            ).fetchone()
        if row is None:
            return None
        return (
            CredentialReservation.model_validate_json(row[0]),
            CredentialEvidence.model_validate_json(row[1]) if row[1] is not None else None,
        )

    def _reserve(self, binding: CredentialReservation) -> bool:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if binding.destination is not None and binding.action != "confirm_rotate":
                parse_credential_ref(binding.destination)
                # The canonical destination before @v includes the full UUID.
                destination, _, _ = binding.destination.partition("@")
                if db.execute(
                    """SELECT 1 FROM credential_reservation
                    WHERE json_extract(binding,'$.action') IN ('write','replace','rotate')
                    AND json_extract(binding,'$.destination') GLOB ?""",
                    (destination + "@v*",),
                ).fetchone():
                    return False
            inserted = db.execute(
                "INSERT INTO credential_reservation VALUES (?,?,?,NULL) ON CONFLICT DO NOTHING",
                (
                    binding.identity,
                    binding.domain_id if binding.action == "confirm_rotate" else None,
                    binding.model_dump_json(),
                ),
            ).rowcount
        return inserted == 1

    @staticmethod
    def _distinct_destinations(binding: CredentialReservation) -> bool:
        return (
            binding.original is None
            or binding.destination is None
            or parse_credential_ref(binding.original)[0]
            != parse_credential_ref(binding.destination)[0]
        )

    def _claim_dispatch(
        self,
        identity: str,
        context: CredentialAuthorizationContext,
        action: Action,
        original: CredentialRef | None,
        rotation: str | None,
        proof: ProtectionProof | None,
    ) -> tuple[CredentialRef | None, str]:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT binding FROM credential_reservation WHERE identity=? AND evidence IS NULL",
                (identity,),
            ).fetchone()
            if row is None:
                raise ValueError("no pending credential reservation")
            binding = CredentialReservation.model_validate_json(row[0])
            if (
                (identity, context.module, context.account_key, context.purpose, action, original)
                != (
                    binding.identity,
                    binding.issuer,
                    binding.account,
                    binding.purpose,
                    binding.action,
                    binding.original,
                )
                or binding.context_digest != sha256(context.model_dump_json().encode()).hexdigest()
                or binding.protection_authority != (proof.authority if proof else None)
                or binding.protection_evidence != (proof.evidence_id if proof else None)
                or not self._distinct_destinations(binding)
            ):
                raise ValueError("credential dispatch does not match the reservation")
            version = parse_credential_ref(original)[1] if original else None
            destination = binding.destination
            destination_version = parse_credential_ref(destination)[1] if destination else None
            if action == "write":
                expected = f"write-{parse_credential_ref(destination)[0]}" if destination else None
                valid_destination = original is None and destination_version == 1
            elif action == "revoke":
                expected = f"dm3-{identity}"
                valid_destination = original is not None and destination is None
            else:
                expected = rotation if action == "confirm_rotate" else f"dm3-{identity}"
                valid_destination = version is not None and destination_version == version + 1
            if (
                not valid_destination
                or binding.domain_id != expected
                or binding.expected_version != version
            ):
                raise ValueError("invalid reserved credential destination or operation")
            if (
                db.execute(
                    "INSERT INTO credential_reservation_dispatched VALUES (?) ON CONFLICT DO NOTHING",
                    (identity,),
                ).rowcount
                != 1
            ):
                raise ValueError("credential reservation already dispatched")
        return destination, binding.domain_id

    def _complete(self, binding: CredentialReservation, result: CredentialWriteResult) -> None:
        if result.is_uncertain:
            return
        if result.is_success:
            ref = binding.destination or binding.original
            if (
                ref is None
                or result.ref != ref
                or result.operation_id != binding.domain_id
                or result.version != parse_credential_ref(ref)[1]
            ):
                raise ValueError("credential evidence does not match the reservation")
        evidence = CredentialEvidence(
            outcome=result.outcome,
            ref=result.ref,
            version=result.version,
            domain_id=result.operation_id,
        )
        with closing(self._connect()) as db, db:
            updated = db.execute(
                """UPDATE credential_reservation SET evidence=?
                WHERE identity=? AND binding=? AND evidence IS NULL""",
                (evidence.model_dump_json(), binding.identity, binding.model_dump_json()),
            ).rowcount
            if updated != 1:
                existing = db.execute(
                    "SELECT evidence FROM credential_reservation WHERE identity=? AND binding=?",
                    (binding.identity, binding.model_dump_json()),
                ).fetchone()
                if existing is None or existing[0] != evidence.model_dump_json():
                    raise ValueError("credential reservation no longer belongs to this operation")

    def execute(
        self,
        identity: str,
        context: CredentialAuthorizationContext,
        action: Action,
        *,
        original: CredentialRef | None = None,
        rotation: str | None = None,
        secret: str | None = None,
        protection: CredentialRevocationEvidence | None = None,
        handover: RotationHandoverEvidence | None = None,
    ) -> CredentialWriteResult:
        """Allocate a destination and persist the binding before any provider effect."""
        account, purpose, issuer = context.account_key, context.purpose, context.module
        proof = handover if action == "confirm_rotate" else protection
        authority = proof.authority if proof else None
        evidence_id = proof.evidence_id if proof else None
        self._verifier.verify(
            context=context,
            account_key=account,
            purpose=purpose,
            capability=CredentialOperationCapability(
                module=issuer,
                operation=f"{action}_{purpose}",
                is_execution=False,
            ),
        )
        if UUID(identity).version != 4 or UUID(identity).hex != identity:
            raise ValueError("a server operation identity is required")
        existing = self._row(identity)
        if existing is not None:
            prior, _ = existing
            if (issuer, account, purpose, action, original, rotation, authority, evidence_id) != (
                prior.issuer,
                prior.account,
                prior.purpose,
                prior.action,
                prior.original,
                prior.domain_id if prior.action == "confirm_rotate" else None,
                prior.protection_authority,
                prior.protection_evidence,
            ):
                return CredentialWriteResult("conflict")
            return CredentialWriteResult("uncertain")

        version = None
        destination = None
        if action == "write":
            if original is not None or rotation is not None or secret is None:
                raise ValueError("invalid credential write binding")
            destination = new_credential_ref()
            domain_id = f"write-{parse_credential_ref(destination)[0]}"
        else:
            if original is None:
                raise ValueError("the original credential reference is required")
            _, version = parse_credential_ref(original)
            current = self._metadata.get(ref=original)
            if (
                current is None
                or current.is_revoked
                or current.account_key != account
                or current.purpose != purpose
                or current.version != version
            ):
                return CredentialWriteResult("rejected")
            domain_id = f"dm3-{identity}"
            if action == "confirm_rotate":
                if rotation is None:
                    raise ValueError("a staged rotation identity is required")
                domain_id = rotation
                operation = self._metadata.get_operation(operation_id=domain_id)
                if (
                    operation is None
                    or operation.kind != "rotate"
                    or operation.account_key != account
                    or operation.purpose != purpose
                    or operation.ref != original
                    or operation.status != "staged"
                    or operation.rotation_phase != "staged"
                    or operation.new_ref is None
                    or operation.version != version + 1
                ):
                    return CredentialWriteResult("rejected")
                destination = operation.new_ref
            elif action in {"rotate", "replace"}:
                if secret is None:
                    raise ValueError("a replacement value is required")
                destination = new_credential_ref(credential_version=version + 1)

        binding = CredentialReservation(
            identity=identity,
            issuer=issuer,
            account=account,
            purpose=purpose,
            action=action,
            original=original,
            expected_version=version,
            destination=destination,
            domain_id=domain_id,
            protection_authority=authority,
            protection_evidence=evidence_id,
            context_digest=sha256(context.model_dump_json().encode()).hexdigest(),
        )
        if not self._distinct_destinations(binding) or not self._reserve(binding):
            return CredentialWriteResult("conflict")

        if action == "write" and secret is not None:
            result = self._service.write_credential(
                purpose=purpose,
                provider="synthetic",
                account_key=account,
                secret=secret,
                authorization_context=context,
                _reservation=identity,
            )
        elif action == "revoke" and original is not None:
            result = self._service.revoke_credential(
                ref=original,
                account_key=account,
                authorization_context=context,
                revocation_evidence=protection,
                _reservation=identity,
            )
        elif action == "confirm_rotate" and handover is not None:
            result = self._service.confirm_rotation(
                operation_id=domain_id,
                account_key=account,
                authorization_context=context,
                handover_evidence=handover,
                _reservation=identity,
            )
        elif action in {"replace", "rotate"} and original is not None and secret is not None:
            method = (
                self._service.replace_credential
                if action == "replace"
                else self._service.rotate_credential
            )
            result = method(
                ref=original,
                account_key=account,
                new_secret=secret,
                authorization_context=context,
                _reservation=identity,
            )
        else:
            result = CredentialWriteResult("rejected")
        self._complete(binding, result)
        return result

    def lookup(
        self,
        identity: str,
        *,
        issuer: str,
        account: str,
        purpose: str,
        action: Action,
    ) -> CredentialWriteResult | None:
        """Read the original durable verdict. A partial effect remains unresolved."""
        row = self._row(identity)
        if row is None:
            return None
        binding, evidence = row
        if (identity, issuer, account, purpose, action) != (
            binding.identity,
            binding.issuer,
            binding.account,
            binding.purpose,
            binding.action,
        ):
            return None
        if not self._distinct_destinations(binding):
            return None
        if evidence is not None:
            return evidence.result()

        return self._durable_result(binding)

    def reconcile(
        self,
        identity: str,
        *,
        issuer: str,
        account: str,
        purpose: str,
        action: Action,
    ) -> CredentialWriteResult | None:
        """Persist verified evidence before the caller reconciles its own journal."""
        result = self.lookup(
            identity, issuer=issuer, account=account, purpose=purpose, action=action
        )
        row = self._row(identity)
        if result is not None and row is not None and row[1] is None:
            self._complete(row[0], result)
        return result

    def _durable_result(self, binding: CredentialReservation) -> CredentialWriteResult | None:
        # These durable milestones are written by the shared credential service,
        # after the provider acknowledgement. Lookup never touches the provider.
        account, purpose, action = binding.account, binding.purpose, binding.action
        operation = self._metadata.get_operation(operation_id=binding.domain_id)
        ref = binding.destination or binding.original
        if operation is None or ref is None:
            return None
        expected_kind = {
            "write": "write",
            "revoke": "revoke",
            "replace": "rotate",
            "rotate": "rotate",
            "confirm_rotate": "rotate",
        }[action]
        initial_ref = ref if action == "write" else binding.original
        version = parse_credential_ref(ref)[1]
        if (
            operation.kind != expected_kind
            or operation.ref != initial_ref
            or operation.account_key != account
            or operation.purpose != purpose
            or operation.version != version
            or (expected_kind == "rotate" and operation.new_ref != binding.destination)
        ):
            return None
        metadata = self._metadata.get(ref=ref)
        if (
            metadata is None
            or metadata.ref != ref
            or metadata.account_key != account
            or metadata.purpose != purpose
            or metadata.version != version
        ):
            return None
        if action in {"replace", "rotate"}:
            complete = operation.status == "staged" and operation.rotation_phase == "staged"
        elif action == "confirm_rotate":
            original = self._metadata.get(ref=binding.original) if binding.original else None
            complete = (
                operation.status == "confirmed"
                and operation.rotation_phase == "confirmed"
                and self._metadata.confirmation_receipt(operation_id=binding.domain_id)
                == binding.identity
                and original is not None
                and original.is_revoked
                and original.account_key == account
                and original.purpose == purpose
                and original.version == binding.expected_version
            )
        else:
            complete = operation.status == "success"
        if not complete or metadata.is_revoked != (action == "revoke"):
            return None
        return CredentialWriteResult(
            "success",
            ref=ref,
            version=version,
            operation_id=binding.domain_id,
        )
