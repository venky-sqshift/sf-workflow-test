"""Smoke test: every schema module imports cleanly with no cycles."""

from __future__ import annotations


def test_schemas_import() -> None:
    import workflow_intel.schemas._base  # noqa: F401
    import workflow_intel.schemas.anchors  # noqa: F401
    import workflow_intel.schemas.confidence  # noqa: F401
    import workflow_intel.schemas.interpretation  # noqa: F401
    import workflow_intel.schemas.primitives  # noqa: F401
    import workflow_intel.schemas.raw_trace  # noqa: F401
    import workflow_intel.schemas.refs  # noqa: F401
    import workflow_intel.schemas.semantic_action  # noqa: F401


def test_registry_imports() -> None:
    from workflow_intel.registry.schema_registry import SchemaRegistry

    # All three v0.6 schemas must be registered.
    assert SchemaRegistry.latest_version("RawTrace") == "0.5.0"
    assert SchemaRegistry.latest_version("SemanticAction") == "0.3.0"
    assert SchemaRegistry.latest_version("InterpretationManifest") == "0.6.0"
