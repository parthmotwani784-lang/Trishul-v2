"""Credential providers: Windows Credential Manager, Linux Secret Service, synthetic.

The Windows native provider uses ctypes to call the Credential Manager API
(CredWrite/CredRead/CredDelete) through a mockable native boundary.  No real
OS-store mutation is authorized in this workstream; tests mock the native API
boundary and use synthetic fixtures.

The Linux Secret Service provider is a contract boundary.  If a new D-Bus
dependency is required, its qualification is deferred until separately approved.
A mocked Linux provider is not production-ready.

The synthetic provider holds synthetic secrets in test memory only and is
never an automatic operational fallback.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
from threading import RLock
from typing import Protocol

# ---------------------------------------------------------------------------
# Native API boundary (mockable in tests)
# ---------------------------------------------------------------------------


class NativeCredentialAPI(Protocol):
    """Platform-native credential store boundary.

    The real implementation calls OS APIs.  Tests substitute a mock so no
    actual credential store is touched.
    """

    def write(self, *, target: str, secret: str, attributes: dict[str, str]) -> bool: ...
    def read(self, *, target: str) -> tuple[str, dict[str, str]] | None: ...
    def delete(self, *, target: str) -> bool: ...
    def is_available(self) -> bool: ...
    def is_locked(self) -> bool: ...


# ---------------------------------------------------------------------------
# Windows Credential Manager provider
# ---------------------------------------------------------------------------

_CRED_TYPE_GENERIC = 1
_CRED_PERSIST_LOCAL_MACHINE = 2


class _CredentialAttribute(ctypes.Structure):
    _fields_ = [
        ("Keyword", wintypes.LPWSTR),
        ("Flags", wintypes.DWORD),
        ("ValueSize", wintypes.DWORD),
        ("Value", wintypes.LPWSTR),
    ]


class _CredentialInfo(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", wintypes.LPWSTR),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.POINTER(_CredentialAttribute)),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


class WindowsCredentialManagerProvider:
    """Windows Credential Manager backend via ctypes.

    All native calls go through the `native` boundary so tests can substitute
    a mock without touching the OS credential store.
    """

    def __init__(self, native: NativeCredentialAPI | None = None) -> None:
        self._native = native if native is not None else _RealWindowsAPI()

    def write(
        self,
        *,
        target: str,
        secret: str,
        attributes: dict[str, str],
    ) -> bool:
        return self._native.write(target=target, secret=secret, attributes=attributes)

    def read(
        self,
        *,
        target: str,
    ) -> tuple[str, dict[str, str]] | None:
        return self._native.read(target=target)

    def delete(self, *, target: str) -> bool:
        return self._native.delete(target=target)

    def is_available(self) -> bool:
        return self._native.is_available()

    def is_locked(self) -> bool:
        # Windows Credential Manager is tied to the user logon session; there
        # is no direct "locked" query.  Treat unavailable as not locked.
        return not self._native.is_available()


class _RealWindowsAPI:
    """Real Windows Credential Manager calls via ctypes.

    Only exercised on Windows.  Not invoked during this workstream's tests.
    """

    def __init__(self) -> None:
        self._advapi32 = ctypes.WinDLL("advapi32.dll", use_last_error=True)

    def is_available(self) -> bool:
        return True

    def write(self, *, target: str, secret: str, attributes: dict[str, str]) -> bool:
        cred = _CredentialInfo()
        cred.Type = _CRED_TYPE_GENERIC
        cred.TargetName = ctypes.c_wchar_p(target)
        cred.Persist = _CRED_PERSIST_LOCAL_MACHINE
        blob = secret.encode("utf-16-le")
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = ctypes.c_wchar_p(secret)
        ok = self._advapi32.CredWriteW(ctypes.byref(cred), 0)
        if not ok:
            raise OSError(f"CredWriteW failed with last error {ctypes.get_last_error()}")
        return True

    def read(self, *, target: str) -> tuple[str, dict[str, str]] | None:
        ptr = ctypes.POINTER(_CredentialInfo)()
        ok = self._advapi32.CredReadW(
            ctypes.c_wchar_p(target), _CRED_TYPE_GENERIC, 0, ctypes.byref(ptr)
        )
        if not ok:
            err = ctypes.get_last_error()
            if err == 1168:  # ERROR_NOT_FOUND
                return None
            raise OSError(f"CredReadW failed with last error {err}")
        try:
            secret = ctypes.wstring_at(
                ptr.contents.CredentialBlob, ptr.contents.CredentialBlobSize // 2
            )
            attrs: dict[str, str] = {}
            for i in range(ptr.contents.AttributeCount):
                attr = ptr.contents.Attributes[i]
                attrs[ctypes.wstring_at(attr.Keyword)] = ctypes.wstring_at(
                    attr.Value, attr.ValueSize // 2
                )
            return secret, attrs
        finally:
            self._advapi32.CredFree(ptr)

    def delete(self, *, target: str) -> bool:
        ok = self._advapi32.CredDeleteW(ctypes.c_wchar_p(target), _CRED_TYPE_GENERIC, 0)
        if not ok:
            err = ctypes.get_last_error()
            if err == 1168:  # ERROR_NOT_FOUND
                return False
            raise OSError(f"CredDeleteW failed with last error {err}")
        return True


# ---------------------------------------------------------------------------
# Linux Secret Service provider contract
# ---------------------------------------------------------------------------


class SecretServiceProvider:
    """Linux Secret Service provider boundary.

    The actual D-Bus/Secret Service implementation requires a new dependency
    (e.g. secretstorage or a native dbus binding).  Until that dependency is
    separately approved, this provider reports `unsupported` and does not
    mutate any store.  A mocked Linux provider is not production-ready.
    """

    def __init__(self, available: bool = False) -> None:
        self._available = available

    def is_available(self) -> bool:
        return self._available

    def is_locked(self) -> bool:
        return not self._available

    def write(self, *, target: str, secret: str, attributes: dict[str, str]) -> bool:
        raise NotImplementedError("Linux Secret Service provider not qualified")

    def read(self, *, target: str) -> tuple[str, dict[str, str]] | None:
        raise NotImplementedError("Linux Secret Service provider not qualified")

    def delete(self, *, target: str) -> bool:
        raise NotImplementedError("Linux Secret Service provider not qualified")


# ---------------------------------------------------------------------------
# Synthetic test provider
# ---------------------------------------------------------------------------


class SyntheticCredentialProvider:
    """Deterministic in-memory provider for tests.

    Holds synthetic secrets in test memory only.  Never an automatic
    operational fallback.
    """

    def __init__(self) -> None:
        self._store: dict[str, tuple[str, dict[str, str]]] = {}
        self._writes = RLock()
        self._locked = False
        self._available = True

    def write(self, *, target: str, secret: str, attributes: dict[str, str]) -> bool:
        with self._writes:
            if not self._available or self._locked:
                return False
            self._store[target] = (secret, dict(attributes))
            return True

    def create(self, *, target: str, secret: str, attributes: dict[str, str]) -> bool:
        """Write a newly allocated destination without overwriting an existing entry."""
        with self._writes:
            if target in self._store:
                return False
            return self.write(target=target, secret=secret, attributes=attributes)

    def read(self, *, target: str) -> tuple[str, dict[str, str]] | None:
        if not self._available:
            return None
        return self._store.get(target)

    def delete(self, *, target: str) -> bool:
        if not self._available or self._locked:
            return False
        return self._store.pop(target, None) is not None

    def is_available(self) -> bool:
        return self._available

    def is_locked(self) -> bool:
        return self._locked or not self._available

    def lock(self) -> None:
        self._locked = True

    def unlock(self) -> None:
        self._locked = False

    def disable(self) -> None:
        self._available = False

    def enable(self) -> None:
        self._available = True

    def snapshot(self) -> dict[str, tuple[str, dict[str, str]]]:
        return dict(self._store)


__all__ = [
    "NativeCredentialAPI",
    "SecretServiceProvider",
    "SyntheticCredentialProvider",
    "WindowsCredentialManagerProvider",
]
