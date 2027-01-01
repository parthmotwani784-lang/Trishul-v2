"""V6 — System Launcher readiness reporting tests."""

from __future__ import annotations

from vishnu.readiness import (
    ComponentReadiness,
    ReadinessReport,
    build_readiness_report,
)


def test_readiness_report_independent_of_night_backtester_and_kaggle():
    report = build_readiness_report()
    assert report.vishnu_ready is True
    assert report.night_backtester_available is False
    assert report.kaggle_available is False
    assert report.broker_dispatch_authorized is False


def test_readiness_components():
    report = build_readiness_report()
    names = {component.name for component in report.components}
    assert names == {
        "vishnu.dataset_qualification",
        "vishnu.frozen_v11_integration",
        "vishnu.screening_validation",
        "vishnu.robustness_compatibility",
        "vishnu.artifact_approval_lifecycle",
        "vishnu.night_backtester_integration",
        "vishnu.a24_registry_handover",
    }

    # All VISHNU-owned components are ready without external modules.
    for component in report.components:
        if component.name.startswith("vishnu.night_backtester_integration"):
            assert component.ready is False
            assert (
                "night_backtester.research_interface"
                in component.missing_authoritative_dependencies
            )
        elif component.name == "vishnu.a24_registry_handover":
            assert component.ready is False
            assert "a24.strategy_registry" in component.missing_authoritative_dependencies
        else:
            assert component.ready is True

    assert isinstance(report, ReadinessReport)
    assert all(isinstance(c, ComponentReadiness) for c in report.components)


def test_readiness_night_backtester_available_when_reported():
    report = build_readiness_report(night_backtester_available=True)
    assert report.night_backtester_available is True
    nb = [c for c in report.components if c.name == "vishnu.night_backtester_integration"][0]
    assert nb.ready is True
    assert nb.missing_authoritative_dependencies == ()


def test_readiness_never_authorizes_broker_dispatch():
    for kwargs in ({}, {"night_backtester_available": True}, {"kaggle_available": True}):
        report = build_readiness_report(**kwargs)
        assert report.broker_dispatch_authorized is False
