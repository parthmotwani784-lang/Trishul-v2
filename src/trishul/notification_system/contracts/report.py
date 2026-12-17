"""Report template, schedule, and payload contracts."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from trishul.contracts.types import (
    Contract,
    Counter,
    Identifier,
    UtcTime,
)

from .types import NotificationCategory, NotificationPriority

# =============================================================================
# Report Templates
# =============================================================================


class ReportTemplate(Contract):
    """Template for structured report generation."""

    schema_version: Literal[1] = 1
    template_id: Identifier
    name: str
    description: str
    category: NotificationCategory

    # Template structure
    sections: list[ReportSection] = Field(default_factory=list)
    required_fields: list[str] = Field(default_factory=list)

    # Rendering
    format: Literal["markdown", "html", "json", "text"] = "markdown"
    include_metadata: bool = True
    include_timestamps: bool = True

    # Scheduling
    default_schedule: ReportSchedule | None = None

    version: int = 1


class ReportSection(Contract):
    """A section within a report template."""

    schema_version: Literal[1] = 1
    section_id: Identifier
    title: str
    content_template: str  # Jinja2-compatible template string
    data_path: str | None = None  # JSONPath to extract section data
    required: bool = True
    order: int = 0

    # Conditional rendering
    condition: str | None = None  # Expression evaluated against report data


# =============================================================================
# Report Scheduling
# =============================================================================


class ReportSchedule(Contract):
    """Report generation and delivery schedule."""

    schedule_id: Identifier
    template_id: Identifier
    name: str

    # Cron-like schedule (UTC)
    cron_expression: str  # e.g., "0 6 * * *" for daily at 06:00 UTC

    # Timezone for cron evaluation
    timezone: str = "UTC"

    # Recipients
    recipients: list[Identifier] = Field(default_factory=list)
    account_ids: list[Identifier] = Field(default_factory=list)  # Empty = all accounts
    firm_ids: list[Identifier] = Field(default_factory=list)  # Empty = all firms

    # Filtering
    categories: list[NotificationCategory] | None = None
    min_priority: NotificationPriority = NotificationPriority.P3

    # Options
    enabled: bool = True
    include_empty: bool = False
    max_age_hours: int = 24  # Only include notifications within this window

    # Delivery
    providers: list[str] = Field(default_factory=lambda: ["in_memory"])


# =============================================================================
# Report Payloads
# =============================================================================


class ReportPayload(Contract):
    """Structured report payload for delivery."""

    kind: Literal["report_payload"]
    schema_version: Literal[1]

    report_id: Identifier
    template_id: Identifier
    schedule_id: Identifier | None

    # Generation metadata
    generated_at: UtcTime
    generation_duration_ms: Counter
    period_start: UtcTime
    period_end: UtcTime

    # Content
    title: str
    summary: str
    sections: list[ReportSectionPayload] = Field(default_factory=list)

    # Source references
    source_notification_ids: list[Identifier] = Field(default_factory=list)
    account_ids: list[Identifier] = Field(default_factory=list)
    firm_ids: list[Identifier] = Field(default_factory=list)

    # Quality markers
    verified_results: bool = True
    experimental_results: bool = False
    failed_validations: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)

    # Rendered output
    rendered_content: str | None = None
    format: Literal["markdown", "html", "json", "text"] = "markdown"


class ReportSectionPayload(Contract):
    """Rendered report section."""

    schema_version: Literal[1] = 1
    section_id: Identifier
    title: str
    content: str
    data: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


# =============================================================================
# Aggregated Reports
# =============================================================================


class AggregatedReport(Contract):
    """Multi-account/firm aggregated report."""

    kind: Literal["aggregated_report"]
    schema_version: Literal[1]

    report_id: Identifier
    name: str
    generated_at: UtcTime
    period_start: UtcTime
    period_end: UtcTime

    # Aggregation scope
    account_ids: list[Identifier]
    firm_ids: list[Identifier]

    # Aggregated metrics
    total_notifications: Counter
    by_priority: dict[NotificationPriority, Counter]
    by_category: dict[NotificationCategory, Counter]
    by_account: dict[Identifier, Counter]
    by_provider: dict[str, Counter]

    # Delivery metrics
    delivered_count: Counter
    failed_count: Counter
    dead_letter_count: Counter
    deduplicated_count: Counter
    suppressed_count: Counter

    # Latency metrics (milliseconds)
    avg_dispatch_latency_ms: float | None = None
    p50_dispatch_latency_ms: float | None = None
    p95_dispatch_latency_ms: float | None = None
    p99_dispatch_latency_ms: float | None = None

    # Quality
    verified_accounts: list[Identifier] = Field(default_factory=list)
    experimental_accounts: list[Identifier] = Field(default_factory=list)
    accounts_with_failures: list[Identifier] = Field(default_factory=list)
