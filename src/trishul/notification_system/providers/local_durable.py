"""Local durable notification provider using file-based storage."""

import asyncio
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiofiles  # type: ignore[import-untyped]
import aiofiles.os  # type: ignore[import-untyped]

from ..contracts.notification import NotificationEnvelope
from ..contracts.routing import RecipientConfig
from ..contracts.types import DeliveryAttempt, DeliveryProvider
from ..ports.provider import (
    DeliveryProviderPort,
    ProviderUnavailableError,
)


class LocalDurableProvider(DeliveryProviderPort):
    """Local file-based durable notification provider.

    Persists delivered notifications to JSON lines files for durability
    across restarts. Suitable for offline testing and development.
    """

    def __init__(
        self,
        storage_path: str | Path = "./notification_data",
        *,
        max_file_size_mb: int = 10,
        rotate_daily: bool = True,
    ):
        """Initialize the local durable provider.

        Args:
            storage_path: Directory for notification storage
            max_file_size_mb: Maximum size per file before rotation
            rotate_daily: Whether to rotate files daily
        """
        self.storage_path = Path(storage_path)
        self.max_file_size = max_file_size_mb * 1024 * 1024
        self.rotate_daily = rotate_daily
        self._current_file: Path | None = None
        self._current_size = 0
        self._file_lock = asyncio.Lock()
        self._healthy = True
        self._metrics: dict[str, float] = defaultdict(float)

    @property
    def provider_type(self) -> DeliveryProvider:
        return DeliveryProvider.LOCAL_DURABLE

    @property
    def supports_async(self) -> bool:
        return True

    @property
    def max_payload_size(self) -> int:
        return 5 * 1024 * 1024  # 5 MB

    async def _ensure_storage(self) -> None:
        """Ensure storage directory exists."""
        await aiofiles.os.makedirs(self.storage_path, exist_ok=True)

    async def _get_current_file(self) -> Path:
        """Get or create the current storage file."""
        async with self._file_lock:
            if self._current_file is None:
                date_str = datetime.now(UTC).strftime("%Y%m%d")
                self._current_file = self.storage_path / f"notifications_{date_str}.jsonl"
                if await aiofiles.os.path.exists(self._current_file):
                    stat = await aiofiles.os.stat(self._current_file)
                    self._current_size = stat.st_size
                else:
                    self._current_size = 0

            # Check rotation
            if self.rotate_daily:
                expected_date = datetime.now(UTC).strftime("%Y%m%d")
                if expected_date not in self._current_file.name:
                    self._current_file = self.storage_path / f"notifications_{expected_date}.jsonl"
                    self._current_size = 0

            if self._current_size >= self.max_file_size:
                date_str = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
                self._current_file = self.storage_path / f"notifications_{date_str}.jsonl"
                self._current_size = 0

            return self._current_file

    async def deliver(
        self,
        envelope: NotificationEnvelope,
        recipient: RecipientConfig,
        *,
        attempt: int,
        timeout_seconds: float = 30.0,
    ) -> DeliveryAttempt:
        """Persist notification to local storage."""
        await self._ensure_storage()

        if not self._healthy:
            raise ProviderUnavailableError(
                f"Provider {self.provider_type.value} marked unhealthy for recipient {recipient.recipient_id}",
                provider=self.provider_type,
                recipient=recipient.recipient_id,
            )

        file_path = await self._get_current_file()

        # Prepare record
        record = {
            "envelope": envelope.model_dump(mode="json"),
            "recipient": recipient.model_dump(mode="json"),
            "attempt": attempt,
            "delivered_at": datetime.now(UTC).isoformat(),
            "provider": self.provider_type.value,
        }

        # Write to file
        line = json.dumps(record, separators=(",", ":")) + "\n"
        async with aiofiles.open(file_path, "a", encoding="utf-8") as f:
            await f.write(line)

        async with self._file_lock:
            self._current_size += len(line.encode("utf-8"))

        # Update metrics
        self._metrics["total_delivered"] += 1
        self._metrics["total_bytes"] += len(line.encode("utf-8"))

        return DeliveryAttempt(
            attempt_id=f"local-{datetime.now(UTC).strftime('%Y%m%d%H%M%S%f')}",
            notification_id=envelope.notification_id,
            provider=self.provider_type,
            recipient=recipient.recipient_id,
            attempted_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
            status="success",
            response_data={"file": str(file_path), "persisted": True},
            latency_ms=5,
        )

    async def validate_recipient(self, recipient: RecipientConfig) -> bool:
        """Validate recipient has a valid address/path."""
        return bool(recipient.address.strip())

    async def health_check(self) -> bool:
        """Check storage is writable."""
        try:
            await self._ensure_storage()
            test_file = self.storage_path / ".health_check"
            async with aiofiles.open(test_file, "w") as f:
                await f.write("ok")
            await aiofiles.os.remove(test_file)
            self._healthy = True
            return True
        except Exception:
            self._healthy = False
            return False

    async def get_delivery_metrics(self) -> dict[str, float]:
        """Get provider metrics."""
        return dict(self._metrics)

    async def get_delivered_notifications(
        self,
        *,
        since: datetime | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Read delivered notifications from storage (for inspection)."""
        await self._ensure_storage()

        files = sorted(self.storage_path.glob("notifications_*.jsonl"))
        results = []

        for file_path in files:
            async with aiofiles.open(file_path, encoding="utf-8") as f:
                async for line in f:
                    if not line.strip():
                        continue
                    record = json.loads(line)
                    if since:
                        delivered_at = datetime.fromisoformat(record["delivered_at"])
                        if delivered_at < since:
                            continue
                    results.append(record)
                    if limit and len(results) >= limit:
                        return results

        return results
