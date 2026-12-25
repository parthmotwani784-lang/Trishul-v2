"""Dashboard module read sources. Each source implements SnapshotSource.

Sources are cold-path, read-only adapters that project contract evidence
into DashboardSnapshot fragments. None mutate trading state.
"""

from .brahma_source import BrahmaSource
from .cached_source import CachedSnapshotSource
from .composite import CompositeSnapshotSource
from .data_factory_source import DataFactorySource
from .guardian_source import GuardianSource
from .mam_source import MamSource
from .night_backtester_source import NightBacktesterSource
from .notifications_source import NotificationsSource
from .risk_source import RiskSource
from .shiva_source import ShivaSource
from .vishnu_source import VishnuSource

__all__ = [
    "BrahmaSource",
    "CachedSnapshotSource",
    "CompositeSnapshotSource",
    "DataFactorySource",
    "GuardianSource",
    "MamSource",
    "NightBacktesterSource",
    "NotificationsSource",
    "RiskSource",
    "ShivaSource",
    "VishnuSource",
]
