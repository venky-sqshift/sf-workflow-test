"""Import-graph guard: validator must not transitively reach the LLM gateway.

This test enforces the most important architectural invariant in the
codebase: the validator package is structurally isolated from any LLM
code path. Verdicts must be deterministic and reproducible.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import workflow_intel.validator as validator_pkg

FORBIDDEN_PREFIXES = (
    "workflow_intel.interpreter",
    "workflow_intel.discovery",
    "anthropic",
    "openai",
)


def _walk_py_files(pkg) -> list[Path]:
    root = Path(pkg.__file__).parent
    return list(root.rglob("*.py"))


def _imports_in(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                out.append(node.module)
    return out


def test_validator_source_files_have_no_forbidden_imports() -> None:
    """Static AST scan: every .py file under validator/ is checked directly."""
    offenders: list[tuple[str, str]] = []
    for path in _walk_py_files(validator_pkg):
        for imp in _imports_in(path):
            for forbidden in FORBIDDEN_PREFIXES:
                if imp == forbidden or imp.startswith(forbidden + "."):
                    offenders.append((str(path), imp))
    assert not offenders, f"Validator forbidden imports: {offenders}"


def test_validator_runtime_modules_carry_no_forbidden_dependencies() -> None:
    """Runtime check: after loading validator, scan sys.modules for taints."""
    import importlib
    import pkgutil

    for m in pkgutil.walk_packages(validator_pkg.__path__, validator_pkg.__name__ + "."):
        importlib.import_module(m.name)

    offenders: list[tuple[str, str]] = []
    for mod_name in list(sys.modules.keys()):
        if not mod_name.startswith("workflow_intel.validator"):
            continue
        mod = sys.modules.get(mod_name)
        if mod is None or not hasattr(mod, "__dict__"):
            continue
        for attr in vars(mod).values():
            attr_mod = getattr(attr, "__module__", None)
            if not isinstance(attr_mod, str):
                continue
            for forbidden in FORBIDDEN_PREFIXES:
                if attr_mod == forbidden or attr_mod.startswith(forbidden + "."):
                    offenders.append((mod_name, attr_mod))
    assert not offenders, f"Validator runtime forbidden imports: {offenders}"
