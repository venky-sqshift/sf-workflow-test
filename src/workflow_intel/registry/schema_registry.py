"""Schema registry — the ONLY deserialization boundary in Workflow Intel.

Every persisted artifact must enter the system through `SchemaRegistry.load`.
This is what makes the schema-version, migration, and content-hash invariants
load-bearing rather than aspirational.

Forbidden anywhere else in the codebase:
    json.loads(open(path).read())  → use SchemaRegistry.load
    Model.model_validate(dict)      → use SchemaRegistry.load
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Type, TypeVar

from pydantic import ValidationError

from workflow_intel.common.canonical_json import canonical_loads
from workflow_intel.common.errors import (
    MigrationError,
    SchemaError,
    UnknownSchemaVersion,
)
from workflow_intel.schemas._base import StrictModel
from workflow_intel.schemas.ambiguity import (
    AMBIGUITY_SCHEMA_VERSION,
    AmbiguityItem,
)
from workflow_intel.schemas.domain_model import (
    DOMAIN_MODEL_SCHEMA_VERSION,
    DomainModelVersion,
)
from workflow_intel.schemas.interpretation import (
    INTERPRETATION_SCHEMA_VERSION,
    InterpretationManifest,
)
from workflow_intel.schemas.raw_trace import RAW_TRACE_SCHEMA_VERSION, RawTrace
from workflow_intel.schemas.rebind_manifest import (
    REBIND_MANIFEST_SCHEMA_VERSION,
    RebindManifest,
)
from workflow_intel.schemas.semantic_action import (
    SEMANTIC_ACTION_SCHEMA_VERSION,
    SemanticAction,
)
from workflow_intel.schemas.workflow_graph import (
    WORKFLOW_GRAPH_SCHEMA_VERSION,
    WorkflowGraph,
)

M = TypeVar("M", bound=StrictModel)

# Each registered schema declares: model class, current version.
_SCHEMAS: dict[str, tuple[Type[StrictModel], str]] = {
    "SemanticAction": (SemanticAction, SEMANTIC_ACTION_SCHEMA_VERSION),
    "RawTrace": (RawTrace, RAW_TRACE_SCHEMA_VERSION),
    "InterpretationManifest": (InterpretationManifest, INTERPRETATION_SCHEMA_VERSION),
    "DomainModelVersion": (DomainModelVersion, DOMAIN_MODEL_SCHEMA_VERSION),
    "AmbiguityItem": (AmbiguityItem, AMBIGUITY_SCHEMA_VERSION),
    "RebindManifest": (RebindManifest, REBIND_MANIFEST_SCHEMA_VERSION),
    "WorkflowGraph": (WorkflowGraph, WORKFLOW_GRAPH_SCHEMA_VERSION),
}

# Migration registry: keyed by (schema_name, from_version) -> migration callable.
_MIGRATIONS: dict[tuple[str, str], Callable[[dict[str, Any]], dict[str, Any]]] = {}


def register_migration(
    schema_name: str, from_version: str
) -> Callable[
    [Callable[[dict[str, Any]], dict[str, Any]]],
    Callable[[dict[str, Any]], dict[str, Any]],
]:
    """Decorator used by migration modules to register an up-migration."""

    def _decorator(
        fn: Callable[[dict[str, Any]], dict[str, Any]],
    ) -> Callable[[dict[str, Any]], dict[str, Any]]:
        key = (schema_name, from_version)
        if key in _MIGRATIONS:
            raise MigrationError(f"Duplicate migration for {key}")
        _MIGRATIONS[key] = fn
        return fn

    return _decorator


class SchemaRegistry:
    """The single deserialization boundary."""

    @staticmethod
    def latest_version(schema_name: str) -> str:
        if schema_name not in _SCHEMAS:
            raise SchemaError(f"Unknown schema: {schema_name!r}")
        return _SCHEMAS[schema_name][1]

    @staticmethod
    def model_for(schema_name: str) -> Type[StrictModel]:
        if schema_name not in _SCHEMAS:
            raise SchemaError(f"Unknown schema: {schema_name!r}")
        return _SCHEMAS[schema_name][0]

    @classmethod
    def load(
        cls, schema_name: str, blob: str | bytes | dict[str, Any]
    ) -> StrictModel:
        """Validate and deserialize a persisted artifact."""
        if isinstance(blob, (bytes, bytearray)):
            data = canonical_loads(bytes(blob).decode("utf-8"))
        elif isinstance(blob, str):
            data = canonical_loads(blob)
        else:
            data = dict(blob)

        if not isinstance(data, dict):
            raise SchemaError(
                f"Expected dict at top level, got {type(data).__name__}"
            )

        version = data.get("schema_version")
        if version is None:
            raise SchemaError(f"Persisted {schema_name} missing 'schema_version'")

        latest = cls.latest_version(schema_name)
        if version != latest:
            data = cls._migrate(schema_name, data, version, latest)

        model_cls = cls.model_for(schema_name)
        try:
            return model_cls.model_validate(data)
        except ValidationError as e:
            raise SchemaError(f"Failed to validate {schema_name}: {e}") from e

    @classmethod
    def load_path(cls, schema_name: str, path: Path) -> StrictModel:
        return cls.load(schema_name, path.read_bytes())

    @classmethod
    def _migrate(
        cls,
        schema_name: str,
        data: dict[str, Any],
        from_version: str,
        to_version: str,
    ) -> dict[str, Any]:
        current = from_version
        out = data
        # Walk the migration chain one step at a time.
        for _ in range(32):
            if current == to_version:
                return out
            key = (schema_name, current)
            if key not in _MIGRATIONS:
                raise UnknownSchemaVersion(
                    f"No migration registered for {schema_name} from {current!r} "
                    f"toward {to_version!r}"
                )
            out = _MIGRATIONS[key](out)
            new_version = out.get("schema_version")
            if new_version == current:
                raise MigrationError(
                    f"Migration {key} did not bump schema_version (still {current!r})"
                )
            if new_version is None:
                raise MigrationError(f"Migration {key} stripped schema_version")
            current = new_version
        raise MigrationError(
            f"Migration chain for {schema_name} from {from_version} to {to_version} "
            f"exceeded 32 hops"
        )

    @classmethod
    def dump(cls, model: StrictModel) -> dict[str, Any]:
        """Dump a model to a JSON-ready dict. Symmetric to `load`."""
        return model.model_dump(mode="json")
