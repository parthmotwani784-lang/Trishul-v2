"""Disposable supervisor process killed by the parent-crash qualification test."""

import asyncio
import json
import sys
from pathlib import Path

from tests.conftest import MockClock
from trishul.notification_system.providers.config import WebhookProviderConfig
from trishul.notification_system.providers.credentials import SyntheticCredentialResolver

from .test_managed_process_delivery import SyntheticWebhook, manager_fixture
from .worker_fixtures import synthetic_provider


class CrashFixtureWebhook(SyntheticWebhook):
    def worker_spec(self):
        spec = super().worker_spec()
        spec.update(runner=synthetic_provider, entered=str(root / "entered.txt"))
        return spec


async def run():
    provider = CrashFixtureWebhook(
        credential_resolver=SyntheticCredentialResolver(),
        config=WebhookProviderConfig(enabled=True, endpoint="https://alerts.example.test/hook"),
    )
    provider.stage = "send"
    provider.effect = str(root / "effect.txt")
    manager, store = await manager_fixture(root, MockClock(), provider)
    manager._dispatch._default_timeout = 30
    original = store.permit_worker

    async def permit(binding):
        result = await original(binding)
        if result:
            print(json.dumps(binding.wire()), flush=True)
        return result

    store.permit_worker = permit
    await manager.drain_once()
    await manager.stop()


root = Path(sys.argv[1])
if __name__ == "__main__":
    asyncio.run(run())
