"""Read-only Phase 13 dashboard foundation; never part of trading authority."""

from .models import DashboardSnapshot
from .service import DashboardService, Principal, SnapshotSource

__all__ = ["DashboardService", "DashboardSnapshot", "Principal", "SnapshotSource"]
