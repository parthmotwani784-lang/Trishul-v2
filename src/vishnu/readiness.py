"""V6 — System Launcher readiness reporting.

Read-only readiness report for VISHNU components. No actual cross-branch
integration, live activation or runtime execution.
"""

from __future__ import annotations

from dataclasses import dataclass

from .adapters.v11_adapter import V11EngineDrift, compute_engine_provenance


@dataclass(frozen=True)
class ComponentReadiness:
    name: str
    ready: bool
    missing_authoritative_dependencies: tuple[str, ...] = ()
    note: str = ""


@dataclass(frozen=True)
class ReadinessReport:
    vishnu_ready: bool
    components: tuple[ComponentReadiness, ...]
    night_backtester_available: bool = False
    kaggle_available: bool = False
    broker_dispatch_authorized: bool = False


def build_readiness_report(
    night_backtester_available: bool = False,
    kaggle_available: bool = False,
) -> ReadinessReport:
    """Report VISHNU component readiness.

    VISHNU is ready for offline qualification independent of Night Backtester
    and Kaggle. Broker dispatch is never authorized by VISHNU.
    """
    try:
        compute_engine_provenance()
        engine_verified = True
    except V11EngineDrift:
        engine_verified = False
    components = (
        ComponentReadiness(
            "vishnu.dataset_qualification",
            ready=True,
            note="synthetic payload integrity only; calendar coverage unverified",
        ),
        ComponentReadiness(
            "vishnu.frozen_v11_integration",
            ready=engine_verified,
            missing_authoritative_dependencies=()
            if engine_verified
            else ("frozen_v11.source_pins",),
            note="read-only adapter; imported source pins checked for this report",
        ),
        ComponentReadiness(
            "vishnu.screening_validation",
            ready=True,
            note="config-driven thresholds; no universal profitability thresholds",
        ),
        ComponentReadiness(
            "vishnu.robustness_compatibility",
            ready=True,
            note="unknown rule compatibility reported as unverified",
        ),
        ComponentReadiness(
            "vishnu.artifact_approval_lifecycle",
            ready=True,
            note="approval never authorizes broker dispatch",
        ),
        ComponentReadiness(
            "vishnu.night_backtester_integration",
            ready=night_backtester_available,
            missing_authoritative_dependencies=()
            if night_backtester_available
            else ("night_backtester.research_interface",),
            note="caller-reported availability only; integration not verified",
        ),
        ComponentReadiness(
            "vishnu.a24_registry_handover",
            ready=False,
            missing_authoritative_dependencies=("a24.strategy_registry",),
            note="typed interface only; registry integration is a separate gate",
        ),
    )
    return ReadinessReport(
        vishnu_ready=engine_verified,
        components=components,
        night_backtester_available=night_backtester_available,
        kaggle_available=kaggle_available,
        broker_dispatch_authorized=False,
    )
