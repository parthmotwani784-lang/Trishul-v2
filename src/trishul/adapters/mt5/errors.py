"""Normalized MT5 error space.

MT5 vendor error codes are normalized into a small, stable error space so the
adapters never leak vendor-specific semantics into V2 contracts or callers.
"""

from __future__ import annotations

from typing import Final


class MT5ErrorCode:
    """Normalized error codes shared across connector and adapters."""

    OK: Final[int] = 0
    UNKNOWN: Final[int] = 1
    CONNECTION_FAILED: Final[int] = 2
    DISCONNECTED: Final[int] = 3
    TIMEOUT: Final[int] = 4
    INVALID_ACCOUNT: Final[int] = 5
    INVALID_SYMBOL: Final[int] = 6
    INVALID_VOLUME: Final[int] = 7
    INVALID_PRICE: Final[int] = 8
    BROKER_REJECTION: Final[int] = 9
    ACCOUNT_MISMATCH: Final[int] = 10
    DUPLICATE_REQUEST: Final[int] = 11
    UNKNOWN_OUTCOME: Final[int] = 12
    RATE_LIMITED: Final[int] = 13
    NOT_CONNECTED: Final[int] = 14
    UNSUPPORTED_OPERATION: Final[int] = 15
    DEMO_REQUIRED: Final[int] = 16
    REAL_ACCOUNT_REJECTED: Final[int] = 17


class MT5Error(Exception):
    """A normalized MT5 error, raised as an exception.

    Carries the normalized error code plus optional vendor-specific details.
    """

    def __init__(self, code: int, message: str, vendor_code: int | None = None, vendor_message: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.vendor_code = vendor_code
        self.vendor_message = vendor_message

    def __bool__(self) -> bool:
        return self.code != MT5ErrorCode.OK

    def __str__(self) -> str:
        return self.message


def ok() -> MT5Error:
    return MT5Error(code=MT5ErrorCode.OK, message="ok")


def vendor_error(code: int, message: str, vendor_code: int | None = None, vendor_message: str | None = None) -> MT5Error:
    return MT5Error(code=code, message=message, vendor_code=vendor_code, vendor_message=vendor_message)
