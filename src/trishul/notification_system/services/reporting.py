"""Notification reporting service - generates structured reports."""

from collections import defaultdict
from datetime import timedelta
from typing import Any
from uuid import uuid4

from trishul.contracts.types import Counter, Identifier, UtcTime
from trishul.ports.clock import Clock

from ..contracts.report import (
    AggregatedReport,
    ReportPayload,
    ReportSchedule,
    ReportSection,
    ReportSectionPayload,
    ReportTemplate,
)
from ..contracts.types import (
    NotificationCategory,
    NotificationPriority,
)
from ..ports.persistence import NotificationPersistencePort
from ..ports.reporting import NotificationReportingPort


class NotificationReportingService(NotificationReportingPort):
    """Service for generating and delivering structured reports."""

    def __init__(
        self,
        persistence: NotificationPersistencePort,
        clock: Clock,
    ):
        """Initialize the reporting service.

        Args:
            persistence: Persistence port for querying notifications
            clock: Injected clock for deterministic timestamps
        """
        self._persistence = persistence
        self._clock = clock
        self._templates: dict[Identifier, ReportTemplate] = {}
        self._schedules: dict[Identifier, ReportSchedule] = {}

    # Template management
    async def get_template(self, template_id: Identifier) -> ReportTemplate | None:
        return self._templates.get(template_id)

    async def set_template(self, template: ReportTemplate) -> None:
        self._templates[template.template_id] = template

    async def list_templates(self) -> list[ReportTemplate]:
        return list(self._templates.values())

    # Schedule management
    async def get_schedule(self, schedule_id: Identifier) -> ReportSchedule | None:
        return self._schedules.get(schedule_id)

    async def set_schedule(self, schedule: ReportSchedule) -> None:
        self._schedules[schedule.schedule_id] = schedule

    async def list_schedules(
        self,
        *,
        enabled_only: bool = True,
        template_id: Identifier | None = None,
    ) -> list[ReportSchedule]:
        schedules = list(self._schedules.values())
        if enabled_only:
            schedules = [s for s in schedules if s.enabled]
        if template_id:
            schedules = [s for s in schedules if s.template_id == template_id]
        return schedules

    async def remove_schedule(self, schedule_id: Identifier) -> bool:
        if schedule_id in self._schedules:
            del self._schedules[schedule_id]
            return True
        return False

    # Report generation
    async def generate_report(
        self,
        template_id: Identifier,
        *,
        period_start: UtcTime,
        period_end: UtcTime,
        account_ids: list[Identifier] | None = None,
        firm_ids: list[Identifier] | None = None,
        categories: list[str] | None = None,
        min_priority: str = "P3",
    ) -> ReportPayload:
        """Generate a report for the given period and scope."""
        template = await self.get_template(template_id)
        if not template:
            raise ValueError(f"Template not found: {template_id}")

        generated_at = self._clock.now_utc()
        report_id = f"report-{uuid4().hex[:16]}"

        # Query notifications from persistence (simplified)
        # In a real implementation, this would query by time range, account, etc.
        notifications = await self._query_notifications(
            period_start=period_start,
            period_end=period_end,
            account_ids=account_ids,
            firm_ids=firm_ids,
            categories=categories,
            min_priority=min_priority,
        )

        # Build sections from template
        sections = []
        for section_template in template.sections:
            section_data = self._extract_section_data(notifications, section_template)
            content = self._render_section(section_template, section_data)
            sections.append(
                ReportSectionPayload(
                    section_id=section_template.section_id,
                    title=section_template.title,
                    content=content,
                    data=section_data,
                )
            )

        # Compute summary
        summary = self._compute_summary(notifications)

        # Quality markers
        verified = all(n.get("verified", True) for n in notifications)
        experimental = any(n.get("experimental", False) for n in notifications)
        failed = [n.get("validation_error") for n in notifications if n.get("validation_error")]
        missing = [n.get("missing_fields") for n in notifications if n.get("missing_fields")]

        payload = ReportPayload(
            schema_version=1,
            kind="report_payload",
            report_id=report_id,
            template_id=template_id,
            schedule_id=None,
            generated_at=generated_at,
            generation_duration_ms=0,  # Would measure actual time
            period_start=period_start,
            period_end=period_end,
            title=template.name,
            summary=summary,
            sections=sections,
            source_notification_ids=[str(n.get("id")) for n in notifications if n.get("id")],
            account_ids=account_ids or [],
            firm_ids=firm_ids or [],
            verified_results=verified,
            experimental_results=experimental,
            failed_validations=[f for f in failed if f is not None],
            missing_information=[m for m in missing if m is not None],
            format=template.format,
        )

        # Render full report
        payload.rendered_content = await self.render_report(payload, format=template.format)

        return payload

    async def generate_aggregated_report(
        self,
        *,
        period_start: UtcTime,
        period_end: UtcTime,
        account_ids: list[Identifier],
        firm_ids: list[Identifier] | None = None,
    ) -> AggregatedReport:
        """Generate an aggregated multi-account report."""
        generated_at = self._clock.now_utc()
        report_id = f"agg-report-{uuid4().hex[:16]}"

        # Query all notifications for accounts
        notifications = await self._query_notifications(
            period_start=period_start,
            period_end=period_end,
            account_ids=account_ids,
            firm_ids=firm_ids,
        )

        # Aggregate metrics
        by_priority: dict[NotificationPriority, Counter] = defaultdict(int)
        by_category: dict[NotificationCategory, Counter] = defaultdict(int)
        by_account: dict[Identifier, Counter] = defaultdict(int)
        by_provider: dict[str, Counter] = defaultdict(int)

        delivered = 0
        failed = 0
        dead_letter = 0
        deduplicated = 0
        suppressed = 0

        latencies = []

        for n in notifications:
            priority = NotificationPriority(n.get("priority", "P3"))
            category = NotificationCategory(n.get("category", "unknown"))
            account = n.get("account_id", "unknown")
            provider = n.get("provider", "unknown")
            status = n.get("status", "pending")

            by_priority[priority] += 1
            by_category[category] += 1
            by_account[account] += 1
            by_provider[provider] += 1

            if status == "delivered":
                delivered += 1
            elif status == "failed":
                failed += 1
            elif status == "dead_letter":
                dead_letter += 1
            elif status == "deduplicated":
                deduplicated += 1
            elif status == "suppressed":
                suppressed += 1

            latency = n.get("dispatch_latency_ms")
            if latency is not None:
                latencies.append(latency)

        # Compute latency percentiles
        latencies.sort()
        avg_latency = sum(latencies) / len(latencies) if latencies else None
        p50 = latencies[len(latencies) // 2] if latencies else None
        p95 = latencies[int(len(latencies) * 0.95)] if latencies else None
        p99 = latencies[int(len(latencies) * 0.99)] if latencies else None

        return AggregatedReport(
            schema_version=1,
            kind="aggregated_report",
            report_id=report_id,
            name=f"Aggregated Report {period_start.date()} to {period_end.date()}",
            generated_at=generated_at,
            period_start=period_start,
            period_end=period_end,
            account_ids=account_ids,
            firm_ids=firm_ids or [],
            total_notifications=len(notifications),
            by_priority=dict(by_priority),
            by_category=dict(by_category),
            by_account=dict(by_account),
            by_provider=dict(by_provider),
            delivered_count=delivered,
            failed_count=failed,
            dead_letter_count=dead_letter,
            deduplicated_count=deduplicated,
            suppressed_count=suppressed,
            avg_dispatch_latency_ms=avg_latency,
            p50_dispatch_latency_ms=p50,
            p95_dispatch_latency_ms=p95,
            p99_dispatch_latency_ms=p99,
        )

    async def get_due_schedules(self, now: UtcTime) -> list[ReportSchedule]:
        """Get schedules due for execution at the given time."""
        # Simplified - would use croniter or similar for real cron evaluation
        due = []
        for schedule in self._schedules.values():
            if not schedule.enabled:
                continue
            # Simple daily check for now
            if schedule.cron_expression == "0 6 * * *":  # Daily at 6 AM UTC
                if now.hour == 6 and now.minute == 0:
                    due.append(schedule)
        return due

    async def execute_schedule(
        self,
        schedule: ReportSchedule,
        *,
        now: UtcTime,
    ) -> ReportPayload:
        """Execute a scheduled report generation and delivery."""
        period_end = now
        period_start = now - timedelta(hours=schedule.max_age_hours)

        report = await self.generate_report(
            schedule.template_id,
            period_start=period_start,
            period_end=period_end,
            account_ids=schedule.account_ids or None,
            firm_ids=schedule.firm_ids or None,
            categories=[c.value for c in schedule.categories] if schedule.categories else None,
            min_priority=schedule.min_priority.value,
        )

        # Deliver to recipients (would integrate with dispatch)
        return report

    async def render_report(
        self,
        payload: ReportPayload,
        *,
        format: str = "markdown",
    ) -> str:
        """Render a report payload to a specific format."""
        if format == "markdown":
            return self._render_markdown(payload)
        elif format == "json":
            import json

            return json.dumps(payload.model_dump(mode="json"), indent=2)
        elif format == "text":
            return self._render_text(payload)
        else:
            return self._render_markdown(payload)

    # Helper methods
    async def _query_notifications(
        self,
        *,
        period_start: UtcTime,
        period_end: UtcTime,
        account_ids: list[Identifier] | None = None,
        firm_ids: list[Identifier] | None = None,
        categories: list[str] | None = None,
        min_priority: str = "P3",
    ) -> list[dict[str, Any]]:
        """Query notifications from persistence."""
        # This would be implemented with actual persistence queries
        # For now, return empty list
        return []

    def _extract_section_data(
        self,
        notifications: list[dict[str, Any]],
        section: ReportSection,
    ) -> dict[str, Any]:
        """Extract data for a report section."""
        # Simplified implementation
        return {"notification_count": len(notifications)}

    def _render_section(self, section: ReportSection, data: dict[str, Any]) -> str:
        """Render a section using its template."""
        # Simplified - would use Jinja2 in real implementation
        return f"{section.title}\n{data}"

    def _compute_summary(self, notifications: list[dict[str, Any]]) -> str:
        """Compute report summary."""
        total = len(notifications)
        if total == 0:
            return "No notifications in this period."

        by_priority: dict[str, int] = defaultdict(int)
        for n in notifications:
            by_priority[n.get("priority", "P3")] += 1

        parts = [f"Total notifications: {total}"]
        for priority in ["P0", "P1", "P2", "P3", "P4"]:
            if by_priority[priority]:
                parts.append(f"  {priority}: {by_priority[priority]}")

        return "\n".join(parts)

    def _render_markdown(self, payload: ReportPayload) -> str:
        """Render report as Markdown."""
        lines = [
            f"# {payload.title}",
            f"**Period:** {payload.period_start} to {payload.period_end}",
            f"**Generated:** {payload.generated_at}",
            "",
            payload.summary,
            "",
        ]

        for section in payload.sections:
            lines.append(f"## {section.title}")
            lines.append(section.content)
            lines.append("")

        if payload.failed_validations:
            lines.append("## Failed Validations")
            for fv in payload.failed_validations:
                lines.append(f"- {fv}")
            lines.append("")

        if payload.missing_information:
            lines.append("## Missing Information")
            for mi in payload.missing_information:
                lines.append(f"- {mi}")
            lines.append("")

        return "\n".join(lines)

    def _render_text(self, payload: ReportPayload) -> str:
        """Render report as plain text."""
        return self._render_markdown(payload).replace("# ", "").replace("## ", "")
