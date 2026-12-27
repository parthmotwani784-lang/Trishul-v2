"""Behavioral tests for credential providers.

Covers the synthetic provider, Windows Credential Manager provider (mocked
native API boundary), Linux Secret Service contract, locked/unavailable
outcomes, native API failures, and unsupported platforms.  No real OS
credential-store mutation is performed.
"""

from __future__ import annotations

import pytest

from trishul.credentials.providers import (
    NativeCredentialAPI,
    SecretServiceProvider,
    SyntheticCredentialProvider,
    WindowsCredentialManagerProvider,
)


class MockNativeAPI:
    """Mock native credential API for testing without OS-store mutation."""

    def __init__(self) -> None:
        self.store: dict[str, tuple[str, dict[str, str]]] = {}
        self.fail_on_write = False
        self.fail_on_read = False
        self.fail_on_delete = False
        self.available = True
        self.locked = False

    def write(self, *, target: str, secret: str, attributes: dict[str, str]) -> bool:
        if not self.available:
            return False
        if self.fail_on_write:
            raise OSError("native write failed")
        self.store[target] = (secret, dict(attributes))
        return True

    def read(self, *, target: str) -> tuple[str, dict[str, str]] | None:
        if not self.available:
            return None
        if self.fail_on_read:
            raise OSError("native read failed")
        return self.store.get(target)

    def delete(self, *, target: str) -> bool:
        if not self.available:
            return False
        if self.fail_on_delete:
            raise OSError("native delete failed")
        return self.store.pop(target, None) is not None

    def is_available(self) -> bool:
        return self.available

    def is_locked(self) -> bool:
        return self.locked


def test_synthetic_provider_write_read_delete() -> None:
    provider = SyntheticCredentialProvider()
    assert provider.write(target="t1", secret="s1", attributes={"k": "v"})
    result = provider.read(target="t1")
    assert result is not None
    assert result[0] == "s1"
    assert result[1] == {"k": "v"}
    assert provider.delete(target="t1")
    assert provider.read(target="t1") is None


def test_synthetic_provider_delete_missing_returns_false() -> None:
    provider = SyntheticCredentialProvider()
    assert not provider.delete(target="nonexistent")


def test_synthetic_provider_locked_rejects_operations() -> None:
    provider = SyntheticCredentialProvider()
    provider.lock()
    assert provider.is_locked()
    assert not provider.write(target="t1", secret="s1", attributes={})
    assert provider.read(target="t1") is None
    assert not provider.delete(target="t1")
    provider.unlock()
    assert not provider.is_locked()
    assert provider.write(target="t1", secret="s1", attributes={})


def test_synthetic_provider_unavailable_rejects_operations() -> None:
    provider = SyntheticCredentialProvider()
    provider.disable()
    assert not provider.is_available()
    assert provider.is_locked()
    assert not provider.write(target="t1", secret="s1", attributes={})
    assert provider.read(target="t1") is None
    assert not provider.delete(target="t1")


def test_windows_provider_delegates_to_native_api() -> None:
    native = MockNativeAPI()
    provider = WindowsCredentialManagerProvider(native=native)
    assert provider.write(target="t1", secret="s1", attributes={"k": "v"})
    assert provider.read(target="t1") == ("s1", {"k": "v"})
    assert provider.delete(target="t1")
    assert provider.read(target="t1") is None


def test_windows_provider_native_failure_raises() -> None:
    native = MockNativeAPI()
    native.fail_on_write = True
    provider = WindowsCredentialManagerProvider(native=native)
    with pytest.raises(OSError):
        provider.write(target="t1", secret="s1", attributes={})


def test_windows_provider_unavailable_returns_false() -> None:
    native = MockNativeAPI()
    native.available = False
    provider = WindowsCredentialManagerProvider(native=native)
    assert not provider.is_available()
    assert provider.is_locked()
    assert not provider.write(target="t1", secret="s1", attributes={})
    assert provider.read(target="t1") is None


def test_windows_provider_is_not_linux_secret_service() -> None:
    provider = WindowsCredentialManagerProvider()
    assert not isinstance(provider, SecretServiceProvider)


def test_linux_secret_service_reports_unsupported_by_default() -> None:
    provider = SecretServiceProvider(available=False)
    assert not provider.is_available()
    assert provider.is_locked()
    with pytest.raises(NotImplementedError):
        provider.write(target="t1", secret="s1", attributes={})
    with pytest.raises(NotImplementedError):
        provider.read(target="t1")
    with pytest.raises(NotImplementedError):
        provider.delete(target="t1")


def test_linux_secret_service_qualified_reports_available() -> None:
    # When separately approved and qualified, the Linux provider reports
    # available.  Actual D-Bus implementation is deferred until dependency
    # approval.
    provider = SecretServiceProvider(available=True)
    assert provider.is_available()
    assert not provider.is_locked()


def test_native_api_protocol_is_structural() -> None:
    # The NativeCredentialAPI protocol is structural; any object with the
    # required methods satisfies it.
    api: NativeCredentialAPI = MockNativeAPI()
    assert api.is_available()
    assert api.write(target="t", secret="s", attributes={})
    assert api.read(target="t") == ("s", {})
    assert api.delete(target="t")
