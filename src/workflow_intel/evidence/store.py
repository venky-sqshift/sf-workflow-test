"""Content-addressed local evidence store.

Blobs are written under <project>/evidence/<aa>/<bb>/<full-hash> where
`aa` and `bb` are the first two pairs of hex characters. This keeps any
single directory bounded in size while remaining trivially navigable.

Blobs are immutable. Writes are idempotent: writing the same content twice
is a no-op (and returns the same EvidenceRef).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from workflow_intel.common.errors import LatticeError
from workflow_intel.common.hash_utils import hash_blob


class EvidenceStoreError(LatticeError):
    pass


@dataclass(frozen=True)
class StoredBlob:
    blob_id: str          # "ev_<32hex>"
    size_bytes: int
    path: Path
    kind: str


class EvidenceStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.blobs_dir = root / "evidence"
        self.blobs_dir.mkdir(parents=True, exist_ok=True)

    # ---- writes -------------------------------------------------------------

    def put_bytes(self, data: bytes, kind: str) -> StoredBlob:
        if not isinstance(data, (bytes, bytearray)):
            raise EvidenceStoreError("put_bytes requires bytes")
        blob_id = hash_blob(bytes(data))
        path = self._path_for(blob_id)
        if path.exists():
            return StoredBlob(
                blob_id=blob_id, size_bytes=len(data), path=path, kind=kind
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        # Atomic write: write to a temp file then rename.
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(bytes(data))
        os.replace(tmp, path)
        return StoredBlob(blob_id=blob_id, size_bytes=len(data), path=path, kind=kind)

    def put_json(self, value: Any, kind: str) -> StoredBlob:
        from workflow_intel.common.canonical_json import canonical_dumps

        return self.put_bytes(canonical_dumps(value).encode("utf-8"), kind=kind)

    # ---- reads --------------------------------------------------------------

    def get_bytes(self, blob_id: str) -> bytes:
        path = self._path_for(blob_id)
        if not path.exists():
            raise EvidenceStoreError(f"Evidence blob not found: {blob_id}")
        return path.read_bytes()

    def get_json(self, blob_id: str) -> Any:
        return json.loads(self.get_bytes(blob_id).decode("utf-8"))

    def has(self, blob_id: str) -> bool:
        return self._path_for(blob_id).exists()

    # ---- internals ----------------------------------------------------------

    def _path_for(self, blob_id: str) -> Path:
        if not blob_id.startswith("ev_"):
            raise EvidenceStoreError(f"Invalid evidence id: {blob_id!r}")
        hex_part = blob_id[len("ev_"):]
        if len(hex_part) < 4:
            raise EvidenceStoreError(f"Evidence id too short: {blob_id!r}")
        return self.blobs_dir / hex_part[0:2] / hex_part[2:4] / hex_part
