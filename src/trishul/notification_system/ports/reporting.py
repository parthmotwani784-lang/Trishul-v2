"""Notification reporting port - interface for report generation and delivery."""

from typing import Protocol

from trishul.contracts.types import Identifier, UtcTime

from ..contracts.report import (
    AggregatedReport,
    ReportPayload,
    ReportSchedule,
    ReportTemplate,
)


class NotificationReportingPort(Protocol):
    """Port for generating and delivering structured reports.

    Implementations handle report templating, data aggregation,
    rendering, and scheduled delivery.
    """

    # Template management
    async def get_template(self, template_id: Identifier) -> ReportTemplate | None:
        """Get a report template by ID."""
        ...

    async def set_template(self, template: ReportTemplate) -> None:
        """Store a report template."""
        ...

    async def list_templates(self) -> list[ReportTemplate]:
        """List all available templates."""
        ...

    # Schedule management
    async def get_schedule(self, schedule_id: Identifier) -> ReportSchedule | None:
        """Get a report schedule by ID."""
        ...

    async def set_schedule(self, schedule: ReportSchedule) -> None:
        """Store a report schedule."""
        ...

    async def list_schedules(
        self,
        *,
        enabled_only: bool = True,
        template_id: Identifier | None = None,
    ) -> list[ReportSchedule]:
        """List report schedules."""
        ...

    async def remove_schedule(self, schedule_id: Identifier) -> bool:
        """Remove a report schedule."""
        ...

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
        """Generate a report for the given period and scope.

        Args:
            template_id: Template to use
            period_start: Report period start
            period_end: Report period end
            account_ids: Optional account filter
            firm_ids: Optional firm filter
            categories: Optional category filter
            min_priority: Minimum priority to include

        Returns:
            Generated ReportPayload
        """
        ...

    async def generate_aggregated_report(
        self,
        *,
        period_start: UtcTime,
        period_end: UtcTime,
        account_ids: list[Identifier],
        firm_ids: list[Identifier] | None = None,
    ) -> AggregatedReport:
        """Generate an aggregated multi-account report.

        Args:
            period_start: Report period start
            period_end: Report period end
            account_ids: Accounts to include
            firm_ids: Optional firm filter

        Returns:
            AggregatedReport with cross-account metrics
        """
        ...

    # Scheduled report execution
    async def get_due_schedules(self, now: UtcTime) -> list[ReportSchedule]:
        """Get schedules due for execution at the given time.

        Args:
            now: Current time

        Returns:
            List of due schedules
        """
        ...

    async def execute_schedule(
        self,
        schedule: ReportSchedule,
        *,
        now: UtcTime,
    ) -> ReportPayload:
        """Execute a scheduled report generation and delivery.

        Args:
            schedule: Schedule to execute
            now: Execution time

        Returns:
            Generated report payload
        """
        ...

    # Rendering
    async def render_report(
        self,
        payload: ReportPayload,
        *,
        format: str = "markdown",
    ) -> str:
        """Render a report payload to a specific format.

        Args:
            payload: Report payload to render
            format: Output format (markdown, html, json, text)

        Returns:
            Rendered report string
        """
        ...
