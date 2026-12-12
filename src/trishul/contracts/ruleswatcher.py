"""Versioned offline RulesWatcher wire records."""

from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from .rule_evidence import HttpsLocator, Interval, Text
from .types import Contract, Counter, Digest, Fence, Identifier, UtcTime

Format = Literal["html", "text", "sitemap", "pdf", "dynamic"]
Task = Literal["refresh", "discover", "audit"]
CaptureResult = Literal[
    "changed",
    "noise",
    "unchanged",
    "not_modified",
    "unsupported",
    "invalid",
    "blocked",
    "missing",
    "transient",
    "budget_exhausted",
    "discovered",
    "audited",
]
Mode = Literal["manual", "automatic", "hybrid"]
MAX_SEED = 256
PathRule = Annotated[str, StringConstraints(min_length=1, max_length=1024)]


class Scope(Contract):
    issuer: Text
    policy_scope: Digest
    locale: Identifier
    rights_id: Identifier


class Destination(Contract):
    host: Identifier
    path: PathRule
    allow_descendants: bool
    query_keys: Annotated[tuple[Identifier, ...], Field(max_length=12)]


class Source(Contract):
    source_id: Identifier
    revision: Fence
    predecessor: Digest | None
    scope: Scope
    url: HttpsLocator
    format: Format
    destinations: Annotated[tuple[Destination, ...], Field(min_length=1, max_length=12)]
    role: Literal["official_root", "help_center", "terms", "program", "sitemap"]
    effective: Interval
    rights: Literal["blocked", "metadata_only", "synthetic_bytes"]
    priority: Literal["active_mandatory", "daily"]
    enabled: bool
    fresh_seconds: Annotated[int, Field(gt=0, le=604800)]
    authored_by: Identifier


class ResearchSeed(Contract):
    source_id: Identifier
    issuer: Text
    requested_url: HttpsLocator
    resolved_url: HttpsLocator
    source_kind: Text
    launch_candidate: bool
    monitoring_enabled: Literal[False]
    verified_current: Literal[False]


class Budget(Contract):
    attempts_per_day: Annotated[int, Field(gt=0, le=100)]
    extracts_per_day: Annotated[int, Field(gt=0, le=20)]
    tokens_per_day: Annotated[int, Field(ge=0, le=200000)]
    currency_microunits_per_day: Annotated[int, Field(ge=0, le=10000000)]


class CaptureRecord(Contract):
    kind: Literal["watch_capture"]
    source_digest: Digest
    slot_key: Digest
    observed_at: UtcTime
    result: CaptureResult
    status_code: Annotated[int, Field(ge=100, le=599)] | None
    final_url: HttpsLocator | None
    format: Format | None
    raw_sha256: Digest | None
    semantic_sha256: Digest | None
    previous_capture: Digest | None
    retained: bool
    reason: Identifier


class SourceHealth(Contract):
    source_digest: Digest
    recorded_at: UtcTime
    last_validated_at: UtcTime | None
    fresh_until: UtcTime | None
    observation: CaptureResult | None
    hold_recommended: bool
    authorizes_new_risk: Literal[False]


ClaimValue = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:+%-]{0,95}$"),
]


class FieldClaim(Contract):
    rule_type: Identifier
    field: Identifier
    value: ClaimValue
    start: Counter
    end: Fence


class Extraction(Contract):
    document_digest: Digest
    claims: Annotated[tuple[FieldClaim, ...], Field(max_length=200)]

    @model_validator(mode="after")
    def unique_supported_fields(self) -> Self:
        keys = {(c.rule_type, c.field) for c in self.claims}
        if len(keys) != len(self.claims) or any(c.end <= c.start for c in self.claims):
            raise ValueError("Ambiguous field evidence")
        return self


class UnsupportedFinding(Contract):
    occurrence: Identifier
    source_digest: Digest
    capture_digest: Digest
    capability: Identifier
    version_needed: Fence
    reason: Identifier
    authorizes_new_risk: Literal[False]


class DiscoveryProposal(Contract):
    origin_source: Digest
    capture_digest: Digest
    url: HttpsLocator
    category: Literal["official_root", "help_center", "terms", "program", "sitemap"]
    scope: Scope
    approved: Literal[False]


class AffectedBinding(Contract):
    account_scope: Digest
    policy_scope: Digest
    mode: Mode


class Impact(Contract):
    account_scope: Digest
    mode: Mode
    retain_manual_limits: Literal[True]
    hold_recommended: bool


class ChangeSet(Contract):
    source_digest: Digest
    capture_digest: Digest
    previous_capture: Digest | None
    semantic_digest: Digest
    extracted: Extraction
    impact: Annotated[tuple[Impact, ...], Field(max_length=200)]
    hold_recommended: bool
    authorizes_new_risk: Literal[False]


class WatchReview(Contract):
    operation: Identifier
    subject: Digest
    scope: Digest
    proposer: Identifier
    reviewer: Identifier
    request_digest: Digest
    predecessor: Digest | None
    action: Literal["register", "approve", "reject", "revoke", "rollback"]
    rollback_target: Digest | None
    issued_at: UtcTime
    expires_at: UtcTime

    @model_validator(mode="after")
    def valid_review(self) -> Self:
        if self.proposer == self.reviewer or self.issued_at >= self.expires_at:
            raise ValueError("Distinct actors and positive approval lifetime required")
        if self.action in {"revoke", "rollback"} and self.predecessor is None:
            raise ValueError("A transition must have a predecessor")
        if (self.action == "rollback") != (self.rollback_target is not None):
            raise ValueError("Rollback requires exactly one target")
        return self


class WatchDecision(Contract):
    review: WatchReview
    decided_at: UtcTime
    authorizes_new_risk: Literal[False]
