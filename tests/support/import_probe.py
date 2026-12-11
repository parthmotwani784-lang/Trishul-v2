"""Inert event sentinel for an installed package in a fresh interpreter."""

import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

if not sys.flags.isolated:
    raise RuntimeError("Run the probe with Python isolated mode")

attempts: list[str] = []
blocked = {"socket.__new__", "urllib.Request", "subprocess.Popen", "os.system", "os.startfile"}


def deny(event: str) -> None:
    attempts.append(event)
    raise AssertionError(f"Unavailable capability: {event}")


def sentinel(event: str, args: tuple[object, ...]) -> None:
    if event in blocked:
        deny(event)
    if event == "open" and len(args) == 3 and isinstance(args[2], int):
        write = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
        if args[2] & write:
            deny("write")


sys.addaudithook(sentinel)
for event in sorted(blocked):
    try:
        sys.audit(event)
    except AssertionError:
        continue
    raise AssertionError(f"Sentinel did not deny {event}")
assert set(attempts) == blocked
attempts.clear()


def deny_environment(*args: Any, **kwargs: Any) -> Any:
    deny("environment read")


# A normal Python launcher may consult its environment before this probe is loaded.
getenv: Callable[..., str | None] = os.getenv
environment_type = type(os.environ)
get_item = environment_type.__getitem__
os.getenv = deny_environment
environment_type.__getitem__ = deny_environment
try:
    import trishul
    import trishul.environment
    import trishul.structured_logging
finally:
    os.getenv = getenv
    environment_type.__getitem__ = get_item

assert Path(str(trishul.__file__)).resolve().is_relative_to(Path(sys.prefix).resolve())
assert not attempts, attempts
assert "pydantic" not in sys.modules

if sys.argv[1:] == ["contracts"]:
    import trishul.contracts
    import trishul.ports.clock
    import trishul.ports.persistence

    assert not attempts, attempts
