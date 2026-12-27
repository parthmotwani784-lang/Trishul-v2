"""Private worker bootstrap. Only inherited pipes carry authorized input.

The parent establishes Windows containment before sending the initial binding.
Linux parent-death containment and the lifetime guard precede READY. No provider
or credential object is deserialized before the permission packet arrives.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import pickle
import sys
from typing import Any

from .process_ownership import OperationGuard, arm_child_containment, ownership_scope
from .provider_worker import MAX_FRAME, MAX_INPUT


def main() -> None:
    stream = sys.stdout.buffer
    logging.disable(logging.CRITICAL)

    def emit(event: str, **data: object) -> None:
        frame = (
            json.dumps({"binding": binding, "event": event, **data}, allow_nan=False).encode()
            + b"\n"
        )
        if len(frame) > MAX_FRAME:
            raise RuntimeError("worker evidence exceeds limit")
        stream.write(frame)
        stream.flush()

    try:
        line = sys.stdin.buffer.readline(MAX_FRAME + 1)
        if len(line) > MAX_FRAME:
            return
        initial = json.loads(line)
        binding = initial["binding"]
        arm_child_containment(initial["parent_pid"], initial["budget"])
        if binding["scope"] != ownership_scope():
            return
        guard = OperationGuard.acquire(binding["nonce"], "worker")
        if guard is None:
            return
        emit("ready")
        length = int.from_bytes(sys.stdin.buffer.read(4), "big")
        if not 0 < length <= MAX_INPUT:
            return
        content = sys.stdin.buffer.read(length)
        if len(content) != length:
            return
        # The pipe is inherited/private. Pickle is used only for trusted parent
        # input (resolver/factory), never for untrusted worker output.
        payload: Any = pickle.loads(content)
        payload["_binding"] = binding
        with open(os.devnull, "w") as sink:
            sys.stdout = sink
            sys.stderr = sink
            runner = payload["runner"]
            result = runner(payload, lambda evidence: emit("accepted", evidence=evidence))
            if hasattr(result, "__await__"):
                result = asyncio.run(result)
        emit("result", **result)
    except BaseException:
        # Raw exceptions, credential references and traceback chains never leave
        # the worker. EOF/unknown is the conservative parent classification.
        try:
            emit("bootstrap_failed")
        except BaseException:
            pass
    finally:
        # Keep the guard owned until OS process teardown. No Python finalizer is
        # allowed to perform an effect after explicitly releasing that guard.
        os._exit(0)


if __name__ == "__main__":
    main()
