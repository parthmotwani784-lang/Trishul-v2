"""Compare exact cash-headroom kernels on synthetic bounded work."""

import argparse
import json
import multiprocessing
import pickle
import sys
import sysconfig
from collections.abc import Callable
from concurrent.futures import Executor, ProcessPoolExecutor, ThreadPoolExecutor
from decimal import Context, Decimal, localcontext
from time import perf_counter_ns, process_time_ns

type CashRow = tuple[Decimal, Decimal, Decimal, Decimal]


def headroom(rows: tuple[CashRow, ...]) -> list[Decimal]:
    with localcontext(Context(prec=512)):
        return [
            max(Decimal(0), min(limit - used, room, ceiling)) for limit, used, room, ceiling in rows
        ]


def vector(rows: tuple[CashRow, ...]) -> list[Decimal]:
    import pyarrow as pa
    import pyarrow.compute as pc  # type: ignore[import-untyped]

    # Exercise checked Arrow arithmetic and exact fixed-point storage, including conversion cost.
    dtype = pa.decimal128(24, 8)
    limit, used, room, ceiling = (
        pa.array(column, type=dtype) for column in zip(*rows, strict=True)
    )
    remaining = pc.subtract_checked(limit, used)
    zero = pa.scalar(Decimal(0), type=remaining.type)
    result: list[Decimal] = pc.max_element_wise(
        pc.min_element_wise(remaining, room.cast(remaining.type), ceiling.cast(remaining.type)),
        zero,
    ).to_pylist()
    return result


def observe(action: Callable[[], list[Decimal]], reference: list[Decimal]) -> dict[str, int]:
    wall, cpu = perf_counter_ns(), process_time_ns()
    values = action()
    result = {"wall_ns": perf_counter_ns() - wall, "parent_cpu_ns": process_time_ns() - cpu}
    if values != reference:
        raise RuntimeError("Exact arithmetic parity failure")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, choices=(128, 8192, 65536), default=8192)
    args = parser.parse_args()
    rows: tuple[CashRow, ...] = tuple(
        (
            Decimal("10000.00000001"),
            Decimal((i * 127) % 1_200_001).scaleb(-2),
            Decimal((i * 199) % 400_001 - 10_000).scaleb(-2),
            Decimal((i * 31) % 5_001).scaleb(-2),
        )
        for i in range(args.rows)
    )
    parts = tuple(rows[i : i + args.rows // 4] for i in range(0, args.rows, args.rows // 4))
    oracle = headroom(rows)
    report: dict[str, object] = {
        "rows": len(rows),
        "workers": 4,
        "input_pickle_bytes": sum(len(pickle.dumps(part)) for part in parts),
        "output_pickle_bytes": len(pickle.dumps(oracle)),
        "arrow_input_decimal_payload_bytes": len(rows) * 4 * 16,
        "gil_enabled": sys._is_gil_enabled(),
        "free_thread_build": bool(sysconfig.get_config_var("Py_GIL_DISABLED")),
        "serial": [observe(lambda: headroom(rows), oracle) for _ in range(5)],
        "arrow": [observe(lambda: vector(rows), oracle) for _ in range(5)],
    }
    for name, pool in (
        ("threads", ThreadPoolExecutor(max_workers=4)),
        (
            "processes",
            ProcessPoolExecutor(max_workers=4, mp_context=multiprocessing.get_context("spawn")),
        ),
    ):
        with pool:

            def work(worker: Executor = pool) -> list[Decimal]:
                return [value for part in worker.map(headroom, parts) for value in part]

            report[name] = [observe(work, oracle) for _ in range(6)]
    print(json.dumps(report))


if __name__ == "__main__":
    main()
