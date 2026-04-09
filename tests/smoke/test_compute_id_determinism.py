"""compute_id must be deterministic and prefix-correct."""

from __future__ import annotations

from workflow_intel.common.hash_utils import PREFIXES, compute_id, verify_prefix


def test_compute_id_is_deterministic() -> None:
    payload = {"a": 1, "b": [2, 3], "c": {"d": "x"}}
    a = compute_id("SemanticAction", payload)
    b = compute_id("SemanticAction", payload)
    assert a == b


def test_compute_id_is_key_order_independent() -> None:
    a = compute_id("SemanticAction", {"a": 1, "b": 2})
    b = compute_id("SemanticAction", {"b": 2, "a": 1})
    assert a == b


def test_compute_id_changes_on_content_change() -> None:
    a = compute_id("SemanticAction", {"a": 1})
    b = compute_id("SemanticAction", {"a": 2})
    assert a != b


def test_compute_id_uses_correct_prefix() -> None:
    for schema_name, prefix in PREFIXES.items():
        artifact_id = compute_id(schema_name, {"x": 1})
        assert artifact_id.startswith(f"{prefix}_")
        assert verify_prefix(artifact_id, schema_name)
