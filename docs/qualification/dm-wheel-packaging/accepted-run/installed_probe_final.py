import hashlib
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import sys
import tomllib
import zipfile

prefix, source, wheel = map(Path, sys.argv[1:4])
assert platform.python_implementation() == "CPython"
assert sys.version_info[:3] == (3, 14, 11)
assert sys.flags.isolated and sys.dont_write_bytecode
assert Path(sys.prefix).resolve() == prefix.resolve()
assert sys.prefix != sys.base_prefix
assert "PYTHONPATH" not in os.environ and "PYTHONHOME" not in os.environ
for entry in sys.path:
    assert Path(entry).resolve() not in {(source / "src").resolve(), (source / "research/backtesting").resolve()}
print("version:", sys.version)
print("executable:", sys.executable)
print("prefix:", sys.prefix)
print("base_prefix:", sys.base_prefix)
print("sys.path:", json.dumps(sys.path))
import trishul
print("trishul.__file__:", trishul.__file__)
assert Path(trishul.__file__).resolve().is_relative_to(prefix.resolve())
site = prefix / "Lib/site-packages"
assert not list(site.glob("__editable__*"))
distribution = importlib.metadata.distribution("trishul-v2")
direct = json.loads(distribution.read_text("direct_url.json"))
assert not direct.get("dir_info", {}).get("editable", False)
digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
assert digest == sys.argv[4]
if "hashes" in direct["archive_info"]:
    assert direct["archive_info"]["hashes"]["sha256"] == digest
assert direct["url"] == wheel.resolve().as_uri()
print("wheel_sha256:", digest)
print("direct_url:", json.dumps(direct, sort_keys=True))
lock = tomllib.loads((source / "uv.lock").read_text(encoding="utf-8"))
pins = {p["name"].lower().replace("_", "-"): p["version"] for p in lock["package"]}
for item in sorted(importlib.metadata.distributions(), key=lambda d: d.metadata["Name"]):
    name = item.metadata["Name"].lower().replace("_", "-")
    assert pins[name] == item.version, (name, item.version)
    assert Path(item.locate_file("")).resolve().is_relative_to(prefix.resolve())
    print("locked_distribution:", name, item.version)
owned = sorted([*source.glob("src/trishul/configuration/*.py"),
                *source.glob("src/trishul/credentials/*.py"),
                source / "src/trishul/contracts/credential.py",
                source / "src/trishul/contracts/config_management.py"])
with zipfile.ZipFile(wheel) as archive:
    for original in owned:
        relative = original.relative_to(source / "src")
        installed = site / relative
        assert archive.read(relative.as_posix()) == original.read_bytes()
        assert installed.read_bytes() == original.read_bytes()
        name = relative.as_posix().removesuffix(".py").replace("/", ".")
        if name.endswith(".__init__"):
            name = name.removesuffix(".__init__")
        module = importlib.import_module(name)
        assert Path(module.__file__).resolve() == installed.resolve()
        print("verified_wheel_module:", name, installed, hashlib.sha256(installed.read_bytes()).hexdigest())
print("verified_DM_module_count:", len(owned))
print("installed_wheel_provenance: passed")
