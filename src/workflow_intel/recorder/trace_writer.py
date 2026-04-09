"""Persists a finalized RawTrace to disk under <project>/raw_traces/."""

from __future__ import annotations

from pathlib import Path

from workflow_intel.common.canonical_json import canonical_dumps
from workflow_intel.registry.schema_registry import SchemaRegistry
from workflow_intel.schemas.raw_trace import RawTrace


def write_trace(trace: RawTrace, project_dir: Path) -> Path:
    out_dir = project_dir / "raw_traces"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{trace.id}.json"
    data = SchemaRegistry.dump(trace)
    path.write_text(canonical_dumps(data), encoding="utf-8")
    return path
