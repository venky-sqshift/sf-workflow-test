"""CI guard: AST-scan every workflow_intel.* module for forbidden imports.

Run via `make boundaries` or as a pre-commit hook.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

# Forbidden imports keyed by the package the file lives in.
FORBIDDEN: dict[str, list[str]] = {
    "workflow_intel.validator": [
        "workflow_intel.interpreter",
        "workflow_intel.discovery",
        "workflow_intel.recorder",
        "workflow_intel.observer",
        "anthropic",
        "openai",
    ],
    "workflow_intel.executor": [
        "workflow_intel.interpreter",
        "workflow_intel.recorder",
        "workflow_intel.observer",
    ],
    "workflow_intel.generator": [
        "workflow_intel.executor",
        "workflow_intel.recorder",
        "workflow_intel.observer",
    ],
    "workflow_intel.graph": [
        "workflow_intel.recorder",
        "workflow_intel.observer",
        "workflow_intel.executor",
    ],
    "workflow_intel.adapters": [
        "workflow_intel.interpreter",
        "workflow_intel.generator",
    ],
    "workflow_intel.schemas": [
        "workflow_intel.recorder",
        "workflow_intel.observer",
        "workflow_intel.interpreter",
        "workflow_intel.discovery",
        "workflow_intel.executor",
        "workflow_intel.generator",
        "workflow_intel.adapters",
        "workflow_intel.reporter",
        "playwright",
        "anthropic",
        "openai",
    ],
    "workflow_intel.common": [
        "workflow_intel.recorder",
        "workflow_intel.observer",
        "workflow_intel.interpreter",
        "workflow_intel.discovery",
        "workflow_intel.executor",
        "workflow_intel.generator",
        "workflow_intel.adapters",
        "workflow_intel.reporter",
        "workflow_intel.validator",
        "workflow_intel.registry",
        "workflow_intel.schemas",
    ],
    "workflow_intel.registry": [
        "workflow_intel.recorder",
        "workflow_intel.observer",
        "workflow_intel.executor",
        "workflow_intel.interpreter",
    ],
    "workflow_intel.discovery": [
        "workflow_intel.recorder",
        "workflow_intel.observer",
        "workflow_intel.executor",
        "workflow_intel.generator",
        "workflow_intel.graph",
        "workflow_intel.validator",
        "workflow_intel.reporter",
    ],
}

SRC_ROOT = Path(__file__).resolve().parents[1] / "src"


def module_name_for(path: Path) -> str:
    rel = path.relative_to(SRC_ROOT).with_suffix("")
    return ".".join(rel.parts)


def imports_in(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                out.append(node.module)
    return out


def main() -> int:
    violations: list[str] = []
    file_count = 0
    for py in SRC_ROOT.rglob("*.py"):
        file_count += 1
        mod = module_name_for(py)
        for pkg, forbidden in FORBIDDEN.items():
            if not (mod == pkg or mod.startswith(pkg + ".")):
                continue
            for imp in imports_in(py):
                for f in forbidden:
                    if imp == f or imp.startswith(f + "."):
                        violations.append(
                            f"{mod}: forbidden import {imp!r} (rule: {pkg})"
                        )
    if violations:
        print("Import boundary violations:")
        for v in violations:
            print(f"  {v}")
        return 1
    print(f"OK — scanned {file_count} files, no violations.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
