"""Run from a temporary cwd without PYTHONPATH: installed import/process proof."""

import asyncio
import hashlib
import importlib.metadata
import json
import sys
from pathlib import Path
from uuid import uuid4

import trishul.notification_system as package
from trishul.notification_system.contracts.worker import WorkerBinding
from trishul.notification_system.providers.config import WebhookProviderConfig
from trishul.notification_system.providers.credentials import SyntheticCredentialResolver
from trishul.notification_system.providers.external import run_provider
from trishul.notification_system.services.process_ownership import (
    OperationGuard,
    operation_quiescent,
    ownership_scope,
)
from trishul.notification_system.services.provider_worker import ProviderWorkerSupervisor


async def check() -> None:
    worktree = Path(sys.argv[1]).resolve()
    installed = Path(package.__file__).resolve().parent
    assert not installed.is_relative_to(worktree / "src")
    hashes = {}
    for source in sorted((worktree / "src/trishul/notification_system").rglob("*.py")):
        relative = source.relative_to(worktree / "src/trishul/notification_system")
        actual = installed / relative
        expected = hashlib.sha256(source.read_bytes()).hexdigest()
        assert hashlib.sha256(actual.read_bytes()).hexdigest() == expected, str(relative)
        hashes[str(relative)] = expected
    supervisor = ProviderWorkerSupervisor(max_workers=1)
    binding = WorkerBinding(
        uuid4().hex,
        ownership_scope(),
        "wheel-health",
        "health",
        "webhook",
        "health",
        1,
        "health",
        "nonmutating",
    )
    guard = OperationGuard.acquire(binding.nonce, "preparation")
    assert guard is not None

    async def permit() -> bool:
        return True

    async def accepted(evidence: dict[str, int | bool]) -> bool:
        raise AssertionError("disabled nonmutating health cannot accept delivery")

    result = await supervisor.execute(
        binding,
        guard,
        {
            "runner": run_provider,
            "provider": "webhook",
            "config": WebhookProviderConfig(enabled=False, endpoint="https://1.1.1.1/hook"),
            "resolver": SyntheticCredentialResolver(),
            "health": True,
        },
        budget_seconds=5,
        permit=permit,
        accepted=accepted,
    )
    assert result.quiescent and result.outcome == "failed"
    assert operation_quiescent(binding.nonce, binding.scope)
    assert await supervisor.shutdown()
    print(
        json.dumps(
            {
                "executable": sys.executable,
                "package": str(installed),
                "version": importlib.metadata.version("trishul-v2"),
                "source_hashes": hashes,
                "isolated_process": "confirmed exited; disabled health; no network or delivery",
            },
            indent=2,
        )
    )


asyncio.run(check())
