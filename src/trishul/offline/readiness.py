"""Startup readiness states, checkers, and structured typed report.

Nonmutating preflight readiness checks for the TRISHUL V2 system launcher.
Never constructs OfflineRuntime; never opens any database writable.
"""

from dataclasses import dataclass
from enum import StrEnum
from importlib import import_module
from pathlib import Path
import shutil
import sys

from ..contracts.types import Contract
from ..ports.clock import Clock
from .settings import OfflineSettings


class ReadinessState(StrEnum):
    READY = "READY"
    DEGRADED = "DEGRADED"
    BLOCKED = "BLOCKED"
    RECOVERING = "RECOVERING"
    UNAVAILABLE = "UNAVAILABLE"
    NOT_INTEGRATED = "NOT_INTEGRATED"
    NOT_CHECKED = "NOT_CHECKED"


@dataclass(frozen=True, slots=True)
class ReadinessCheck(Contract):
    name: str
    state: ReadinessState
    message: str
    detail: dict | None = None


@dataclass(frozen=True, slots=True)
class ReadinessReport(Contract):
    schema_version: str
    mode: str
    environment: ReadinessCheck
    configuration: ReadinessCheck
    storage: ReadinessCheck
    modules: tuple[ReadinessCheck, ...]
    recovery: ReadinessCheck
    blocking_errors: tuple[str, ...]
    nonblocking_warnings: tuple[str, ...]
    recommended_actions: tuple[str, ...]
    preflight_decision: ReadinessState
    operational_readiness: ReadinessState | None
    observed_at: str


# Interpreter floor per project baseline.
EXPECTED_MAJOR = 3
EXPECTED_MINOR = 14
EXPECTED_MICRO = 11

# Modules whose importability is checked during preflight.
_REQUIRED_MODULES: tuple[str, ...] = (
    "pydantic",
    "trishul.contracts.identity",
    "trishul.contracts.policy_integration",
    "trishul.risk_authority.guardian",
    "trishul.shiva.execution",
    "trishul.a24.lifecycle",
    "trishul.dashboard.service",
    "trishul.notification_system.services.manager",
)

# Optional modules whose absence degrades but does not block.
_OPTIONAL_MODULES: tuple[str, ...] = (
    "trishul.offline.research",
    "trishul.dashboard.web",
)

# Minimum free disk space in bytes for the fixture root.
_MIN_FREE_BYTES = 64 * 1024 * 1024  # 64 MiB


def _interpreter_check() -> ReadinessCheck:
    major, minor, micro = sys.version_info[:3]
    # CPython 3.14.11 is the project baseline; 3.14.10 is authorized for
    # isolated development and diagnostic testing. Any 3.14.x is acceptable.
    ok = (major, minor) == (EXPECTED_MAJOR, EXPECTED_MINOR)
    state = ReadinessState.READY if ok else ReadinessState.BLOCKED
    message = (
        f"CPython {major}.{minor}.{micro} is supported for offline operation"
        if ok
        else f"CPython {major}.{minor}.{micro} is not supported (expected 3.14.x)"
    )
    return ReadinessCheck(
        "interpreter",
        state,
        message,
        {"version": ".".join(str(v) for v in sys.version_info[:3]), "executable": sys.executable},
    )


def _dependencies_check() -> ReadinessCheck:
    missing: list[str] = []
    for mod in _REQUIRED_MODULES:
        try:
            import_module(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        return ReadinessCheck(
            "dependencies",
            ReadinessState.UNAVAILABLE,
            f"required modules unavailable: {', '.join(missing)}",
            {"missing": tuple(missing)},
        )
    return ReadinessCheck(
        "dependencies", ReadinessState.READY, "required modules importable", None
    )


def _storage_check(root: Path) -> ReadinessCheck:
    resolved = root.resolve(strict=False)
    if not resolved.exists():
        return ReadinessCheck(
            "storage",
            ReadinessState.BLOCKED,
            f"fixture root does not exist: {resolved}",
            {"root": str(resolved)},
        )
    if not resolved.is_dir():
        return ReadinessCheck(
            "storage",
            ReadinessState.BLOCKED,
            f"fixture root is not a directory: {resolved}",
            {"root": str(resolved)},
        )
    try:
        free = shutil.disk_usage(resolved).free
    except OSError:
        free = 0
    if free < _MIN_FREE_BYTES:
        return ReadinessCheck(
            "storage",
            ReadinessState.BLOCKED,
            f"insufficient disk space: {free} bytes free, {_MIN_FREE_BYTES} required",
            {"root": str(resolved), "free_bytes": free},
        )
    return ReadinessCheck(
        "storage",
        ReadinessState.READY,
        "fixture root accessible with sufficient disk space",
        {"root": str(resolved), "free_bytes": free},
    )


def _configuration_check(settings: OfflineSettings) -> ReadinessCheck:
    try:
        # OfflineSettings is already validated by construction; re-affirm
        # mandatory invariants without mutating anything.
        if not settings.accounts:
            return ReadinessCheck(
                "configuration",
                ReadinessState.DEGRADED,
                "no offline accounts configured",
                {"accounts": 0},
            )
        aliases = set(settings.accounts.keys())
        if len(aliases) != len(settings.accounts):
            return ReadinessCheck(
                "configuration",
                ReadinessState.BLOCKED,
                "duplicate account aliases detected",
                {"aliases": sorted(aliases)},
            )
        return ReadinessCheck(
            "configuration",
            ReadinessState.READY,
            f"{len(settings.accounts)} offline account(s) configured",
            {"account_count": len(settings.accounts)},
        )
    except Exception as exc:  # pragma: no cover - defensive
        return ReadinessCheck(
            "configuration",
            ReadinessState.UNAVAILABLE,
            f"configuration invalid: {type(exc).__name__}",
        )


def _modules_check() -> ReadinessCheck:
    degraded: list[str] = []
    for mod in _OPTIONAL_MODULES:
        try:
            import_module(mod)
        except ImportError:
            degraded.append(mod)
    if degraded:
        return ReadinessCheck(
            "modules",
            ReadinessState.DEGRADED,
            f"optional modules unavailable: {', '.join(degraded)}",
            {"unavailable": tuple(degraded)},
        )
    return ReadinessCheck("modules", ReadinessState.READY, "all modules available", None)


def run_preflight(root: Path, settings: OfflineSettings) -> ReadinessReport:
    """Run nonmutating preflight readiness checks.

    Never constructs OfflineRuntime. Never opens any database writable.
    Returns a typed ReadinessReport with a preflight decision.
    """
    env = _interpreter_check()
    deps = _dependencies_check()
    storage = _storage_check(root)
    config = _configuration_check(settings)
    modules = _modules_check()

    blocking: list[str] = []
    warnings: list[str] = []
    actions: list[str] = []

    module_states = (deps, storage, config, modules)
    for check in module_states:
        if check.state in (ReadinessState.UNAVAILABLE, ReadinessState.BLOCKED):
            blocking.append(f"{check.name}: {check.message}")
        elif check.state == ReadinessState.DEGRADED:
            warnings.append(f"{check.name}: {check.message}")

    if env.state != ReadinessState.READY:
        blocking.append(f"environment: {env.message}")

    if blocking:
        decision = ReadinessState.BLOCKED
        actions.append("resolve blocking conditions before startup")
    elif warnings:
        decision = ReadinessState.DEGRADED
        actions.append("review degraded optional dependencies")
    else:
        decision = ReadinessState.READY

    from datetime import UTC, datetime

    observed_at = datetime.now(UTC).isoformat()

    return ReadinessReport(
        schema_version="1",
        mode="preflight",
        environment=env,
        configuration=config,
        storage=storage,
        modules=module_states,
        recovery=ReadinessCheck(
            "recovery",
            ReadinessState.NOT_CHECKED,
            "recovery evaluated post-preflight under ownership",
            None,
        ),
        blocking_errors=tuple(blocking),
        nonblocking_warnings=tuple(warnings),
        recommended_actions=tuple(actions),
        preflight_decision=decision,
        operational_readiness=None,
        observed_at=observed_at,
    )


def evaluate_operational_readiness(recovery_result: str | None) -> ReadinessState:
    """Map recovery outcome to operational readiness state.

    recovery_result values:
      - "recovered" -> READY
      - "recovering" -> RECOVERING
      - "lifecycle_pending" -> BLOCKED
      - None / unknown -> UNAVAILABLE
    """
    if recovery_result == "recovered":
        return ReadinessState.READY
    if recovery_result == "recovering":
        return ReadinessState.RECOVERING
    if recovery_result == "lifecycle_pending":
        return ReadinessState.BLOCKED
    return ReadinessState.UNAVAILABLE
