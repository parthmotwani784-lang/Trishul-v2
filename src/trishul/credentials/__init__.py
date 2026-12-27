"""Shared credential infrastructure for TRISHUL V2.

Neutral shared package — not owned by the dashboard.  Consumable by SHIVA,
BRAHMA, Notifications and future authorized modules without importing the
dashboard frontend or management HTTP service.
"""

from .interface import (
    CredentialOutcome,
    CredentialReadResult,
    CredentialResolutionOutcome,
    CredentialService,
    CredentialWriteResult,
)

__all__ = [
    "CredentialOutcome",
    "CredentialReadResult",
    "CredentialResolutionOutcome",
    "CredentialService",
    "CredentialWriteResult",
]
