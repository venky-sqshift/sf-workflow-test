"""SchemaRegistry round-trip checks."""

from __future__ import annotations

import pytest

from workflow_intel.common.errors import SchemaError
from workflow_intel.registry.schema_registry import SchemaRegistry


def test_unknown_schema_rejected() -> None:
    with pytest.raises(SchemaError):
        SchemaRegistry.load("NotARealSchema", {"schema_version": "0.0.0"})


def test_missing_schema_version_rejected() -> None:
    with pytest.raises(SchemaError):
        SchemaRegistry.load("SemanticAction", {})


def test_latest_versions_match_constants() -> None:
    from workflow_intel.schemas.interpretation import INTERPRETATION_SCHEMA_VERSION
    from workflow_intel.schemas.raw_trace import RAW_TRACE_SCHEMA_VERSION
    from workflow_intel.schemas.semantic_action import SEMANTIC_ACTION_SCHEMA_VERSION

    assert SchemaRegistry.latest_version("SemanticAction") == SEMANTIC_ACTION_SCHEMA_VERSION
    assert SchemaRegistry.latest_version("RawTrace") == RAW_TRACE_SCHEMA_VERSION
    assert (
        SchemaRegistry.latest_version("InterpretationManifest")
        == INTERPRETATION_SCHEMA_VERSION
    )
