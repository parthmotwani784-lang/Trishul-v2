"""Import-boundary test: SHIVA Phase 1 modules must not import production MT5 transport."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

MODULES = [
    "trishul.shiva.ports.broker",
    "trishul.shiva.adapters.mt5_shim",
    "trishul.shiva.broker_evidence",
    "trishul.shiva.execution",
]

FORBIDDEN = ("metatrader5", "import mt5", "from mt5")


def _source_paths():
    root = Path(__file__).resolve().parents[2] / "src"
    return {module: root / (module.replace(".", "/") + ".py") for module in MODULES}


def test_phase1_modules_source_has_no_mt5_transport_import():
    for module, path in _source_paths().items():
        assert path.is_file(), f"missing source for {module}: {path}"
        text = path.read_text(encoding="utf-8").lower()
        for token in FORBIDDEN:
            assert token not in text, f"{module} references forbidden MT5 token: {token}"


def test_importing_phase1_modules_does_not_load_mt5_transport():
    before = set(sys.modules)
    for module in MODULES:
        importlib.import_module(module)
    after = set(sys.modules)
    mt_modules = {name for name in (after - before) if any(t in name.lower() for t in FORBIDDEN)}
    assert not mt_modules, f"MT5 transport modules loaded: {sorted(mt_modules)}"
