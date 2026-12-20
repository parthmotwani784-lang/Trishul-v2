"""Check the inward import surface authorized through Phase 7."""

import argparse
import ast
import sys
from graphlib import CycleError, TopologicalSorter
from importlib.util import resolve_name
from pathlib import Path

ADAPTER_IMPORTS = {
    "trishul.dashboard.models": {"pydantic"},
    "trishul.dashboard.web": {"http"},
    "trishul.dashboard.__main__": {"os"},
    "trishul.offline.__main__": {"asyncio", "os", "pydantic"},
    "trishul.offline.observer": {"asyncio", "sqlite3"},
    "trishul.offline.research": {"asyncio", "os"},
    "trishul.offline.settings": {"pydantic"},
    "trishul.simulator.contracts": {"pydantic"},
    "trishul.simulator.sizing_experiment": {"pydantic"},
    "trishul.simulator.checkpoint": {"sqlite3"},
    "trishul.simulator.experimental_settlement": {"sqlite3"},
    "trishul.simulator.orchestrator": {"research_factory", "shared_features", "sqlite3"},
    "trishul.simulator.replay": {"pyarrow"},
    "trishul.notification_system.providers.local_durable": {"aiofiles", "asyncio"},
    "trishul.notification_system.providers.control_plane": {"asyncio"},
    "trishul.notification_system.providers.in_memory": {"asyncio"},
    "trishul.notification_system.providers.failure_injection": {"asyncio"},
    "trishul.notification_system.services.sqlite_persistence": {"aiosqlite", "asyncio"},
    "trishul.notification_system.services.dispatch": {"asyncio"},
    "trishul.notification_system.services.persistence": {"asyncio"},
    "trishul.notification_system.services.monitoring": {"asyncio"},
}
UNAVAILABLE = {
    "_socket",
    "asyncio",
    "ctypes",
    "ftplib",
    "http",
    "importlib",
    "multiprocessing",
    "os",
    "smtplib",
    "socket",
    "sqlite3",
    "ssl",
    "subprocess",
    "urllib",
}
DYNAMIC = {"__import__", "eval", "exec"}
LAYERS = {
    "foundation": {"foundation"},
    "contracts": {"contracts"},
    "ports": {"contracts", "ports"},
    "data_factory": {"contracts", "data_factory"},
    "firm_intelligence": {"contracts", "firm_intelligence"},
    "risk_authority": {"contracts", "firm_intelligence", "ports", "risk_authority"},
    "account_management": {"contracts", "risk_authority", "account_management"},
    "rule_evidence": {"contracts", "ports", "rule_evidence"},
    "ruleswatcher": {"contracts", "ports", "rule_evidence", "ruleswatcher"},
    "shiva": {"contracts", "risk_authority", "shiva"},
    "dashboard": {"contracts", "dashboard"},
    "notification_system": {"contracts", "ports", "notification_system"},
    "offline": {
        "contracts",
        "ports",
        "a24",
        "risk_authority",
        "shiva",
        "dashboard",
        "notification_system",
        "offline",
    },
    "a24": {"contracts", "a24", "risk_authority", "shiva", "account_management"},
    "simulator": {
        "a24",
        "contracts",
        "dashboard",
        "data_factory",
        "firm_intelligence",
        "offline",
        "ports",
        "risk_authority",
        "shiva",
        "simulator",
    },
}


def layer(module: str) -> str:
    part = module.split(".")[1:2]
    return part[0] if part and part[0] in LAYERS else "foundation"


def module_name(root: Path, path: Path) -> str:
    parts = path.relative_to(root).with_suffix("").parts
    return ".".join(("trishul", *(parts[:-1] if parts[-1] == "__init__" else parts)))


def validate(root: Path) -> list[str]:
    sources = {module_name(root, path): path for path in sorted(root.rglob("*.py"))}
    if "trishul" not in sources:
        return ["Foundation package is missing"]
    graph: TopologicalSorter[str] = TopologicalSorter()
    issues: list[str] = []
    for module, path in sources.items():
        graph.add(module)
        package = module if path.name == "__init__.py" else module.rpartition(".")[0]
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
            if isinstance(node, ast.Name) and node.id in DYNAMIC:
                issues.append(f"{path.name}:{node.lineno}: dynamic loading via {node.id}")
            if isinstance(node, ast.Attribute) and node.attr in DYNAMIC:
                issues.append(f"{path.name}:{node.lineno}: dynamic loading via {node.attr}")
            if isinstance(node, ast.Import):
                targets = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                try:
                    base = resolve_name("." * node.level + (node.module or ""), package)
                except ImportError:
                    issues.append(f"{path.name}:{node.lineno}: invalid relative import")
                    continue
                targets = [base, *(f"{base}.{a.name}" for a in node.names)]
            else:
                continue

            for target in targets:
                top = target.split(".")[0]
                if top == "builtins" and target.rpartition(".")[2] in DYNAMIC:
                    issues.append(f"{path.name}:{node.lineno}: dynamic loading via {target}")
                if top == "trishul":
                    if target in sources and target != "trishul":
                        graph.add(module, target)
                        shared_calendar = (
                            module
                            in {
                                "trishul.firm_intelligence",
                                "trishul.rule_evidence.evaluate",
                                "trishul.risk_authority.checkpoints",
                            }
                            and target == "trishul.data_factory.calendar"
                        )
                        integration = module in {
                            "trishul.risk_authority.checkpoints",
                            "trishul.risk_authority.integration_store",
                            "trishul.risk_authority.policy_checks",
                            "trishul.risk_authority.policy_ledger",
                        } and target in {
                            "trishul.rule_evidence.evaluate",
                            "trishul.rule_evidence.policies",
                            "trishul.rule_evidence.store",
                            "trishul.ruleswatcher.store",
                        }
                        if (
                            layer(target) not in LAYERS[layer(module)]
                            and not shared_calendar
                            and not integration
                        ):
                            issues.append(
                                f"{path.name}:{node.lineno}: forbidden layer import {target}"
                            )
                    elif isinstance(node, ast.Import) and target not in sources:
                        issues.append(f"{path.name}:{node.lineno}: unknown local module {target}")
                    elif (
                        isinstance(node, ast.ImportFrom)
                        and target == targets[0]
                        and target not in sources
                    ):
                        issues.append(f"{path.name}:{node.lineno}: unknown local module {target}")
                elif top in {
                    "research_factory",
                    "shared_features",
                    "strategy_v5",
                    "strategy_v6",
                } and layer(module) in {"a24", "offline"}:
                    continue
                elif top in ADAPTER_IMPORTS.get(module, set()):
                    continue
                elif top == "pydantic" and (
                    layer(module) == "contracts"
                    or module.startswith("trishul.notification_system.contracts.")
                ):
                    continue
                elif top == "sqlite3" and module in {
                    "trishul.risk_authority.ledger",
                    "trishul.risk_authority.guardian",
                    "trishul.risk_authority.guardian_store",
                    "trishul.risk_authority.integration_store",
                    "trishul.risk_authority.exposure_index",
                    "trishul.risk_authority.policy_checks",
                    "trishul.risk_authority.policy_ledger",
                    "trishul.rule_evidence.store",
                    "trishul.rule_evidence.policies",
                    "trishul.ruleswatcher.store",
                    "trishul.shiva.execution",
                    "trishul.shiva.protected_fixture",
                    "trishul.a24.features",
                    "trishul.a24.registry",
                    "trishul.a24.protected_reservation",
                    "trishul.a24.feedback_journal",
                    "trishul.a24.lifecycle",
                    "trishul.a24.protective_exit",
                }:
                    continue
                elif top in {"duckdb", "pyarrow"} and module == "trishul.data_factory.store":
                    continue
                elif (
                    module == "trishul.data_factory.calendar"
                    and isinstance(node, ast.ImportFrom)
                    and (node.module, tuple(alias.name for alias in node.names))
                    in {
                        ("importlib.resources", ("files",)),
                        ("importlib.metadata", ("PackageNotFoundError", "version")),
                    }
                ):
                    continue
                elif (
                    module in {"trishul.ruleswatcher.transport", "trishul.ruleswatcher.content"}
                    and isinstance(node, ast.ImportFrom)
                    and node.module == "urllib.parse"
                    and all(alias.name in {"urljoin", "urlsplit"} for alias in node.names)
                ):
                    continue
                elif top in UNAVAILABLE or top not in sys.stdlib_module_names:
                    issues.append(f"{path.name}:{node.lineno}: forbidden import {top}")

    try:
        list(graph.static_order())
    except CycleError as error:
        issues.append(f"Import cycle: {error.args[1]}")
    return sorted(set(issues))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    issues = validate(parser.parse_args().source)
    if issues:
        print("\n".join(issues))
        return 1
    print("Foundation, core and Data Factory import boundaries passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
