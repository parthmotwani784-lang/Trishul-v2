"""Typed configuration contracts for external notification delivery providers.

These contracts describe provider configuration suitable for future Dashboard
Management integration (save/enable/disable routing, view health and last
delivery status, request an explicitly authorized test notification).

They contain credential *references*, not plaintext secrets. Secrets are
resolved at delivery time through a :class:`CredentialResolver` and held in
memory only.

All fields are optional with safe disabled-by-default defaults so existing
``NotificationManager`` behaviour is unchanged: external providers are only
active when explicitly constructed, configured and enabled.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class TlsMode(StrEnum):
    """SMTP TLS modes."""

    PLAINTEXT = "plaintext"
    STARTTLS = "starttls"
    SSL_TLS = "ssl_tls"


class WebhookAuthMechanism(StrEnum):
    """Supported webhook authentication mechanisms."""

    NONE = "none"
    BEARER_TOKEN = "bearer_token"
    BASIC = "basic"
    CUSTOM_HEADER = "custom_header"


class ProviderEnabled(BaseModel):
    """Common enablement and routing filter fields shared by all providers."""

    enabled: bool = Field(
        default=False,
        description="Provider is disabled by default; must be explicitly enabled.",
    )
    categories: list[str] = Field(
        default_factory=list,
        description="Notification categories this provider handles. Empty = all.",
    )
    min_severity: Literal["P0", "P1", "P2", "P3", "P4"] = Field(
        default="P3",
        description="Minimum priority this provider delivers.",
    )


class TelegramProviderConfig(ProviderEnabled):
    """Configuration for :class:`TelegramProvider`."""

    bot_token_reference: str = Field(
        default="",
        description="Credential reference for the Telegram bot token (not the token itself).",
    )
    chat_id: str = Field(
        default="",
        description="Default chat ID destination. Additional destinations come from routing recipients.",
    )
    parse_mode: Literal["HTML", "MarkdownV2", "None"] = Field(
        default="HTML",
        description="Message formatting mode. HTML with escaping is the safe default.",
    )
    max_message_chars: int = Field(
        default=4096,
        ge=1,
        le=4096,
        description="Maximum outgoing message length (Telegram limit is 4096 code points).",
    )

    @field_validator("bot_token_reference", "chat_id")
    @classmethod
    def _non_empty_when_enabled(cls, value: str, info: Any) -> str:
        # Enabled-ness is validated when the provider is constructed, not here,
        # so config objects can be built and inspected without a token.
        return value


class SmtpEmailProviderConfig(ProviderEnabled):
    """Configuration for :class:`SmtpEmailProvider`."""

    host: str = Field(default="", description="SMTP server host.")
    port: int = Field(default=587, ge=1, le=65535, description="SMTP server port.")
    tls_mode: TlsMode = Field(
        default=TlsMode.STARTTLS,
        description="TLS mode. STARTTLS or SSL_TLS required for verified transport; PLAINTEXT is insecure and discouraged.",
    )
    sender_address: str = Field(default="", description="Envelope From / From header address.")
    sender_name: str = Field(default="TRISHUL", description="Friendly sender name.")
    username_reference: str = Field(
        default="",
        description="Credential reference for SMTP AUTH username (optional).",
    )
    password_reference: str = Field(
        default="",
        description="Credential reference for SMTP AUTH password (optional).",
    )
    recipients: list[str] = Field(
        default_factory=list,
        description="Authorized recipient mail addresses (in addition to routing recipients).",
    )
    max_message_chars: int = Field(
        default=1024 * 1024,
        ge=1,
        description="Maximum total message size (headers + body) in bytes.",
    )


class WebhookProviderConfig(ProviderEnabled):
    """Configuration for :class:`WebhookProvider`."""

    endpoint: str = Field(
        default="",
        description="HTTPS webhook destination URL. HTTP and unsafe hosts are rejected.",
    )
    auth_mechanism: WebhookAuthMechanism = Field(
        default=WebhookAuthMechanism.NONE,
        description="Authentication mechanism applied to the configured endpoint only.",
    )
    auth_credential_reference: str = Field(
        default="",
        description="Credential reference for webhook authorization (optional).",
    )
    auth_header_name: str = Field(
        default="Authorization",
        description="Header name used by the CUSTOM_HEADER mechanism.",
    )
    max_request_chars: int = Field(
        default=64 * 1024,
        ge=1,
        description="Maximum serialized request body size in bytes.",
    )
    max_response_chars: int = Field(
        default=64 * 1024,
        ge=1,
        description="Maximum response body read size in bytes.",
    )
    connect_timeout_seconds: float = Field(
        default=10.0,
        gt=0,
        le=60.0,
        description="Connection establishment timeout in seconds.",
    )
    read_timeout_seconds: float = Field(
        default=20.0,
        gt=0,
        le=120.0,
        description="Response read timeout in seconds.",
    )


class NotificationProviderSettings(BaseModel):
    """Aggregate settings for all external delivery providers.

    Intended to be constructed once (for example from Dashboard Management
    configuration) and passed to :class:`NotificationManager` via
    :meth:`NotificationManager.add_provider` for each enabled provider.
    """

    telegram: TelegramProviderConfig = Field(default_factory=TelegramProviderConfig)
    email: SmtpEmailProviderConfig = Field(default_factory=SmtpEmailProviderConfig)
    webhook: WebhookProviderConfig = Field(default_factory=WebhookProviderConfig)

    def enabled_providers(self) -> list[str]:
        """Return provider type names whose config is enabled and usable."""
        names: list[str] = []
        if self.telegram.enabled and self.telegram.bot_token_reference and self.telegram.chat_id:
            names.append("telegram")
        if self.email.enabled and self.email.host and self.email.sender_address:
            names.append("email")
        if self.webhook.enabled and self.webhook.endpoint:
            names.append("webhook")
        return names

    model_config = {
        "title": "NotificationProviderSettings",
        # Never serialize secrets: only references are stored here.
    }
