"""Ambiguity inbox persistence — content-addressed by ambiguity_id (ULID).

Layout:
    <project>/ambiguities/<ambiguity_id>.json

Items are mutable: a status update is performed by writing a new
AmbiguityItem with the same `ambiguity_id`. The store overwrites the
file in place.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from workflow_intel.common.canonical_json import canonical_dumps
from workflow_intel.registry.schema_registry import SchemaRegistry
from workflow_intel.schemas.ambiguity import (
    AmbiguityItem,
    AmbiguityKind,
    AmbiguityStatus,
)


class AmbiguityStore:
    def __init__(self, project_dir: Path) -> None:
        self.project_dir = project_dir
        self.dir = project_dir / "ambiguities"

    # ---- writes -------------------------------------------------------------

    def put(self, item: AmbiguityItem) -> Path:
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.dir / f"{item.ambiguity_id}.json"
        data = SchemaRegistry.dump(item)
        path.write_text(canonical_dumps(data), encoding="utf-8")
        return path

    def put_many(self, items: list[AmbiguityItem]) -> list[Path]:
        return [self.put(i) for i in items]

    # ---- reads --------------------------------------------------------------

    def get(self, ambiguity_id: str) -> AmbiguityItem:
        path = self.dir / f"{ambiguity_id}.json"
        loaded = SchemaRegistry.load_path("AmbiguityItem", path)
        assert isinstance(loaded, AmbiguityItem)
        return loaded

    def list_all(
        self,
        *,
        status_filter: Optional[AmbiguityStatus] = None,
        kind_filter: Optional[AmbiguityKind] = None,
    ) -> list[AmbiguityItem]:
        if not self.dir.exists():
            return []
        out: list[AmbiguityItem] = []
        for p in sorted(self.dir.glob("*.json")):
            try:
                item = SchemaRegistry.load_path("AmbiguityItem", p)
            except Exception:
                continue
            assert isinstance(item, AmbiguityItem)
            if status_filter is not None and item.status != status_filter:
                continue
            if kind_filter is not None and item.kind != kind_filter:
                continue
            out.append(item)
        return out

    def __len__(self) -> int:
        if not self.dir.exists():
            return 0
        return len(list(self.dir.glob("*.json")))
