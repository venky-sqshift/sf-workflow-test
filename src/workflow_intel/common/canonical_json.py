"""Deterministic JSON serialization for content-addressed hashing.

Canonical form:
  - UTF-8
  - sorted object keys (recursive)
  - no insignificant whitespace
  - ensure_ascii=False
  - separators=(",", ":")

Floats are serialized via Python's default repr; callers that need typed
equality (e.g., currency) MUST normalize values to strings before hashing.
"""

from __future__ import annotations

import json
from typing import Any


def canonical_dumps(value: Any) -> str:
    """Return the canonical JSON string for `value`. Stable across runs."""
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def canonical_loads(data: str) -> Any:
    """Inverse of `canonical_dumps`. Provided for symmetry; prefer the registry."""
    return json.loads(data)
