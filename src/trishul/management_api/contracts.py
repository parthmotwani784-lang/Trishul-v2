"""HTTP inputs are separate from trusted evidence and domain records."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints

from trishul.contracts.credential import CredentialPurpose

Label = Annotated[str, StringConstraints(min_length=1, max_length=128)]
Version = Annotated[int, Field(ge=1, le=2**63 - 1)]


class DTO(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Empty(DTO):
    pass


class Login(DTO):
    principal_name: Label
    login_secret: Annotated[SecretStr, Field(max_length=43, exclude=True)]


class Reauth(DTO):
    login_secret: Annotated[SecretStr, Field(max_length=43, exclude=True)]


class VersionInput(DTO):
    desired_version: Version


class ApprovalInput(VersionInput):
    decision: Literal["approve", "reject"]


class NewSecret(DTO):
    new_secret: Annotated[SecretStr, Field(min_length=1, max_length=16384, exclude=True)]


class CredentialInput(DTO):
    purpose: CredentialPurpose
    secret: Annotated[SecretStr, Field(min_length=1, max_length=16384, exclude=True)]


class AccountInput(DTO):
    type: Literal["account"]
    alias: Label
    account_number: Label
    login_id: Label | None = None
    broker: Label
    platform: Label
    server: Label
    environment: Literal["demo"]
    account_type: Label
    currency: Label
    execution_enabled: Literal[False] = False
    investor_read_only: bool = False


class ReferenceInput(DTO):
    type: Literal["credential"]
    credential_handle: Label


class DraftInput(DTO):
    module: Label
    payload: Annotated[AccountInput | ReferenceInput, Field(discriminator="type")]
