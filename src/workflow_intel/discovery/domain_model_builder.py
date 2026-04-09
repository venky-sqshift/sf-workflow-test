"""DomainModelBuilder — orchestrates Discovery v0 over a project on disk.

Pipeline:
  1. Load each requested InterpretationManifest from
     <project>/interpretations/<id>.json.
  2. Load every referenced SemanticAction from
     <project>/semantic_actions/sa_<hash>.json.
  3. Feed all actions into a Reconciler.
  4. Materialize Entities, Fields, and a DomainModelVersion.
  5. Persist <project>/domain_models/dm_<hash>.json via SchemaRegistry.

Discovery v0 does NOT call any LLM and does NOT touch the ambiguity inbox.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from workflow_intel.common.canonical_json import canonical_dumps
from workflow_intel.common.clock import now_utc
from workflow_intel.common.errors import LatticeError
from workflow_intel.discovery import DISCOVERY_VERSION
from workflow_intel.discovery.ambiguity_inbox import detect_ambiguities
from workflow_intel.discovery.ambiguity_store import AmbiguityStore
from workflow_intel.discovery.reconciliation import Reconciler
from workflow_intel.registry.schema_registry import SchemaRegistry
from workflow_intel.schemas.ambiguity import AmbiguityItem
from workflow_intel.schemas.domain_model import (
    DomainModelVersion,
    build_domain_model_version,
)
from workflow_intel.schemas.interpretation import InterpretationManifest
from workflow_intel.schemas.semantic_action import SemanticAction

log = logging.getLogger(__name__)


@dataclass
class DiscoveryResult:
    domain_model: DomainModelVersion
    domain_model_path: Path
    loaded_action_count: int
    loaded_manifest_count: int
    ambiguities: list[AmbiguityItem] = None  # type: ignore[assignment]
    ambiguity_paths: list[Path] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.ambiguities is None:
            self.ambiguities = []
        if self.ambiguity_paths is None:
            self.ambiguity_paths = []


class DomainModelBuilder:
    def __init__(
        self,
        *,
        project_dir: Path,
        default_adapter: str = "generic_web",
    ) -> None:
        self.project_dir = project_dir
        self.default_adapter = default_adapter

    # ---- entry point --------------------------------------------------------

    def build(
        self,
        *,
        interpretation_ids: list[str],
        parent_id: Optional[str] = None,
        emit_ambiguities: bool = True,
    ) -> DiscoveryResult:
        if not interpretation_ids:
            raise LatticeError("DomainModelBuilder.build called with no interpretations")

        warnings: list[str] = []

        # Stage 1: load manifests.
        manifests: list[InterpretationManifest] = []
        for iid in interpretation_ids:
            try:
                manifests.append(self._load_manifest(iid))
            except Exception as e:
                warnings.append(f"manifest {iid}: load failed: {e}")

        # Stage 2: load actions referenced by every loaded manifest.
        actions: list[SemanticAction] = []
        seen_action_ids: set[str] = set()
        for m in manifests:
            for sa_id in m.semantic_action_ids:
                if sa_id in seen_action_ids:
                    continue
                seen_action_ids.add(sa_id)
                try:
                    actions.append(self._load_action(sa_id))
                except Exception as e:
                    warnings.append(f"action {sa_id}: load failed: {e}")

        # Stage 3: reconcile.
        reconciler = Reconciler(default_adapter=self.default_adapter)
        for action in actions:
            try:
                reconciler.ingest(action)
            except Exception as e:
                warnings.append(f"action {action.id}: ingest failed: {e}")
        warnings.extend(reconciler.warnings())

        # Stage 4: materialize.
        entities = reconciler.entities()
        fields = reconciler.fields()
        version = build_domain_model_version(
            parent_id=parent_id,
            created_at=now_utc(),
            created_by=f"discovery_v0:{DISCOVERY_VERSION}",
            source_interpretation_ids=[m.interpretation_id for m in manifests],
            source_semantic_action_ids=[a.id for a in actions],
            entities=entities,
            fields=fields,
            relationships=[],
            warnings=warnings,
        )

        # Stage 5: persist domain model.
        path = self._write(version)

        # Stage 6: detect & persist ambiguities.
        ambiguities: list[AmbiguityItem] = []
        ambiguity_paths: list[Path] = []
        if emit_ambiguities:
            ambiguities = detect_ambiguities(domain_model=version)
            store = AmbiguityStore(self.project_dir)
            ambiguity_paths = store.put_many(ambiguities)

        log.info(
            "discovery_v0: built %s with %d entities, %d fields, %d ambiguities, %d warnings",
            version.id,
            len(entities),
            len(fields),
            len(ambiguities),
            len(warnings),
        )

        return DiscoveryResult(
            domain_model=version,
            domain_model_path=path,
            loaded_action_count=len(actions),
            loaded_manifest_count=len(manifests),
            ambiguities=ambiguities,
            ambiguity_paths=ambiguity_paths,
        )

    # ---- I/O helpers --------------------------------------------------------

    def _load_manifest(self, interpretation_id: str) -> InterpretationManifest:
        path = self.project_dir / "interpretations" / f"{interpretation_id}.json"
        loaded = SchemaRegistry.load_path("InterpretationManifest", path)
        assert isinstance(loaded, InterpretationManifest)
        return loaded

    def _load_action(self, sa_id: str) -> SemanticAction:
        path = self.project_dir / "semantic_actions" / f"{sa_id}.json"
        loaded = SchemaRegistry.load_path("SemanticAction", path)
        assert isinstance(loaded, SemanticAction)
        return loaded

    def _write(self, version: DomainModelVersion) -> Path:
        out = self.project_dir / "domain_models"
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"{version.id}.json"
        data = SchemaRegistry.dump(version)
        path.write_text(canonical_dumps(data), encoding="utf-8")
        return path
