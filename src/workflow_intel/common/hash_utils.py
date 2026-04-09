"""Content-addressed ID computation.

All Workflow Intel artifact IDs are derived from the SHA-256 hash of their
canonical JSON representation, prefixed by their schema-specific 2-letter tag.

This module is the SINGLE source of `compute_id`. No other module is allowed
to assign an `id` field directly. The schema-registry CI guard enforces this.
"""

from __future__ import annotations

import hashlib
from typing import Any, Final

from workflow_intel.common.canonical_json import canonical_dumps

# Schema prefix registry. Adding a new artifact type requires a PR that
# updates this table AND the corresponding ContentHash regex in
# schemas/_base.py.
PREFIXES: Final[dict[str, str]] = {
    "SemanticAction": "sa",
    "BusinessStateSnapshot": "ss",
    "SnapshotDiff": "sd",
    "TestCase": "tc",
    "Assertion": "as",
    "WorkflowGraph": "wg",
    "WorkflowNode": "wn",
    "WorkflowEdge": "we",
    "Evidence": "ev",
    "RawTrace": "rt",
    "RawEvent": "rv",
    "Entity": "en",
    "Field": "fl",
    "Relationship": "rl",
    "Provenance": "pr",
    "DomainModelVersion": "dm",
}

# Length of the hex truncation. 32 hex chars = 128 bits.
ID_HEX_LENGTH: Final[int] = 32


def sha256_hex(data: bytes) -> str:
    """Return the full hex SHA-256 digest of the given bytes."""
    return hashlib.sha256(data).hexdigest()


def compute_id(schema_name: str, content: dict[str, Any]) -> str:
    """Compute a content-addressed ID for the given schema and content dict.

    The content dict MUST exclude the `id` field itself and any fields
    documented as non-content. It is the caller's responsibility to strip
    these before calling — see schema-specific `_id_payload` helpers.

    Returns:
        A string of the form "<prefix>_<32-hex-chars>".
    """
    if schema_name not in PREFIXES:
        raise KeyError(f"Unknown schema for ID computation: {schema_name!r}")
    prefix = PREFIXES[schema_name]
    canonical = canonical_dumps(content).encode("utf-8")
    digest = sha256_hex(canonical)[:ID_HEX_LENGTH]
    return f"{prefix}_{digest}"


def hash_blob(data: bytes) -> str:
    """Compute the content-addressed ID for an evidence blob."""
    digest = sha256_hex(data)[:ID_HEX_LENGTH]
    return f"ev_{digest}"


def verify_prefix(artifact_id: str, schema_name: str) -> bool:
    """Return True iff `artifact_id` carries the prefix expected for `schema_name`."""
    expected = PREFIXES.get(schema_name)
    if expected is None:
        return False
    return artifact_id.startswith(f"{expected}_")
