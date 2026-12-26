"""Actual subprocess containment tests, independent of provider monkeypatches."""

import asyncio
import json
import subprocess
import sys
import time
from uuid import uuid4

import pytest

from trishul.notification_system.contracts.worker import WorkerBinding
from trishul.notification_system.services.process_ownership import (
    OperationGuard,
    operation_quiescent,
    ownership_scope,
)
from trishul.notification_system.services.provider_worker import ProviderWorkerSupervisor

from .worker_fixtures import operation


def binding():
    return WorkerBinding(
        uuid4().hex,
        ownership_scope(),
        "notification",
        "recipient",
        "telegram",
        "attempt",
        1,
        "outbox",
        "claim-token",
    )


async def execute(mode, budget=3):
    item = binding()
    guard = OperationGuard.acquire(item.nonce, "preparation")
    assert guard is not None
    accepted_results = []

    async def permit():
        assert not operation_quiescent(item.nonce, item.scope)
        return True

    async def accepted(evidence):
        accepted_results.append(evidence)
        return True

    supervisor = ProviderWorkerSupervisor()
    result = await supervisor.execute(
        item,
        guard,
        {"runner": operation, "mode": mode},
        budget_seconds=budget,
        permit=permit,
        accepted=accepted,
    )
    assert operation_quiescent(item.nonce, item.scope)
    assert await supervisor.shutdown()
    return result, accepted_results


async def test_successful_process_is_quiescent_before_return():
    result, _ = await execute("success")
    assert result.outcome == "success"
    assert result.quiescent


async def test_actual_process_termination_on_total_deadline():
    started = time.monotonic()
    result, _ = await execute("blocked", budget=1)
    assert result.outcome == "unknown"
    assert result.quiescent
    assert time.monotonic() - started < 5


async def test_acceptance_survives_blocked_cleanup_and_termination():
    result, evidence = await execute("accepted_cleanup", budget=1)
    assert evidence == [{"status": 200}]
    assert result.outcome == "success"
    assert result.quiescent


async def test_cancellation_waits_for_process_exit():
    item = binding()
    guard = OperationGuard.acquire(item.nonce, "preparation")
    supervisor = ProviderWorkerSupervisor()
    permitted = asyncio.Event()

    async def permit():
        permitted.set()
        return True

    async def accepted(evidence):
        return True

    task = asyncio.create_task(
        supervisor.execute(
            item,
            guard,
            {"runner": operation, "mode": "blocked"},
            budget_seconds=10,
            permit=permit,
            accepted=accepted,
        )
    )
    await asyncio.wait_for(permitted.wait(), 3)
    task.cancel()
    result = await asyncio.wait_for(task, 4)
    assert result.cancelled and result.quiescent
    assert operation_quiescent(item.nonce, item.scope)
    assert await supervisor.shutdown()


async def test_stale_identity_cannot_publish_acceptance():
    result, accepted = await execute("stale_identity")
    assert result.quiescent and result.outcome == "unknown"
    assert accepted == []


async def test_interrupted_worker_ipc_is_unknown():
    result, accepted = await execute("invalid_binding")
    assert result.quiescent and result.outcome == "unknown"
    assert accepted == []


async def test_cancellation_before_permission_never_runs_operation():
    item = binding()
    guard = OperationGuard.acquire(item.nonce, "preparation")
    supervisor = ProviderWorkerSupervisor()

    async def deny():
        return False

    async def accepted(evidence):
        pytest.fail("unpermitted worker cannot accept")

    result = await supervisor.execute(
        item, guard, {"runner": operation}, budget_seconds=3, permit=deny, accepted=accepted
    )
    assert result.quiescent and result.outcome == "unavailable"
    assert operation_quiescent(item.nonce, item.scope)
    assert await supervisor.shutdown()


async def test_worker_startup_failure_is_pretransmission_unavailable(monkeypatch):
    import trishul.notification_system.services.provider_worker as module

    def fail():
        raise OSError("synthetic startup fault")

    monkeypatch.setattr(module, "_spawn", fail)
    result, accepted = await execute("success")
    assert result.outcome == "unavailable" and result.quiescent and accepted == []


@pytest.mark.skipif(
    sys.platform != "win32", reason="injects the Windows Job Object termination API"
)
async def test_termination_failure_quarantines_and_blocks_new_admission(monkeypatch):
    from trishul.notification_system.services.process_ownership import OwnedContainment

    item = binding()
    guard = OperationGuard.acquire(item.nonce, "preparation")
    supervisor = ProviderWorkerSupervisor(termination_wait=0.05)

    def fail(self):
        raise OSError("synthetic termination refusal")

    original = OwnedContainment.terminate
    monkeypatch.setattr(OwnedContainment, "terminate", fail)

    async def permit():
        return True

    async def accepted(evidence):
        return True

    try:
        result = await supervisor.execute(
            item,
            guard,
            {"runner": operation, "mode": "blocked"},
            budget_seconds=1,
            permit=permit,
            accepted=accepted,
        )
        assert result.outcome == "quarantined" and not result.quiescent and supervisor.blocked
        assert not operation_quiescent(item.nonce, item.scope)
        other = binding()
        other_guard = OperationGuard.acquire(other.nonce, "preparation")
        rejected = await supervisor.execute(
            other,
            other_guard,
            {"runner": operation},
            budget_seconds=1,
            permit=permit,
            accepted=accepted,
        )
        assert rejected.outcome == "unavailable"
    finally:
        monkeypatch.setattr(OwnedContainment, "terminate", original)
        owned = supervisor._quarantine.get(item.nonce)
        if owned and owned.process:
            original(owned.job)
            await asyncio.to_thread(owned.process.wait, 3)
            owned.job.close()
            owned.preparation.close()
            for stream in (owned.process.stdin, owned.process.stdout):
                if stream:
                    stream.close()
            supervisor._active.clear()
            supervisor._quarantine.clear()
        assert operation_quiescent(item.nonce, item.scope)


async def test_finite_supervisor_admission(monkeypatch):
    supervisor = ProviderWorkerSupervisor(max_workers=1)
    item = binding()
    entered = asyncio.Event()

    async def permit():
        entered.set()
        return True

    async def accepted(evidence):
        return True

    task = asyncio.create_task(
        supervisor.execute(
            item,
            OperationGuard.acquire(item.nonce, "preparation"),
            {"runner": operation, "mode": "blocked"},
            budget_seconds=10,
            permit=permit,
            accepted=accepted,
        )
    )
    try:
        await asyncio.wait_for(entered.wait(), 3)
        other = binding()
        result = await supervisor.execute(
            other,
            OperationGuard.acquire(other.nonce, "preparation"),
            {"runner": operation},
            budget_seconds=1,
            permit=permit,
            accepted=accepted,
        )
        assert result.outcome == "unavailable" and len(supervisor._active) == 1
    finally:
        task.cancel()
        await asyncio.wait_for(task, 4)
        assert await supervisor.shutdown()


async def test_abrupt_parent_death_kills_owned_worker_and_recovery_does_not_resend(
    tmp_path, mock_clock
):
    from trishul.notification_system.providers.config import WebhookProviderConfig
    from trishul.notification_system.providers.credentials import SyntheticCredentialResolver
    from trishul.notification_system.services.provider_worker import _environment

    from .test_managed_process_delivery import SyntheticWebhook, manager_fixture

    env = _environment()
    parent = subprocess.Popen(
        [
            getattr(sys, "_base_executable", sys.executable),
            "-X",
            "utf8",
            "-m",
            "tests.qualification.notification_system.parent_fixture",
            str(tmp_path),
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        assert parent.stdout is not None
        # This is an owned test process; its stdout carries only the synthetic binding.
        line = await asyncio.wait_for(asyncio.to_thread(parent.stdout.readline), 5)
        if not line:
            assert parent.stderr is not None
            pytest.fail(parent.stderr.read().decode())
        item = json.loads(line)
        entered = tmp_path / "entered.txt"
        until = time.monotonic() + 5
        while not entered.exists() and parent.poll() is None and time.monotonic() < until:
            await asyncio.sleep(0.01)
        assert entered.exists()
        assert not operation_quiescent(item["nonce"], item["scope"])
        parent.kill()
        await asyncio.to_thread(parent.wait, 3)
        until = time.monotonic() + 4
        while not operation_quiescent(item["nonce"], item["scope"]) and time.monotonic() < until:
            await asyncio.sleep(0.01)
        assert operation_quiescent(item["nonce"], item["scope"])
        assert not (tmp_path / "effect.txt").exists()
        mock_clock.advance(301)
        provider = SyntheticWebhook(
            credential_resolver=SyntheticCredentialResolver(),
            config=WebhookProviderConfig(enabled=True, endpoint="https://alerts.example.test/hook"),
        )
        manager, store = await manager_fixture(tmp_path, mock_clock, provider, existing=True)
        try:
            await manager.drain_once()
            row = await store.read_outbox_by_notification_id("process-event")
            assert row.recipient_status == {"recipient": "unknown"}
            assert len(row.attempts) == 1
            assert not (tmp_path / "effect.txt").exists()
        finally:
            await manager.stop()
    finally:
        if parent.poll() is None:
            parent.kill()
            await asyncio.to_thread(parent.wait, 3)
        for stream in (parent.stdout, parent.stderr):
            if stream:
                stream.close()
