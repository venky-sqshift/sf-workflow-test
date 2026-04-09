"""End-to-end Discovery v0 builder over a project on disk."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from workflow_intel.common.canonical_json import canonical_dumps
from workflow_intel.discovery.domain_model_builder import DomainModelBuilder
from workflow_intel.evidence.store import EvidenceStore
from workflow_intel.interpreter.llm_gateway import LLMGateway, MockLLMProvider
from workflow_intel.interpreter.pipeline import InterpreterPipeline
from workflow_intel.recorder.trace_writer import write_trace
from workflow_intel.registry.schema_registry import SchemaRegistry
from workflow_intel.schemas.raw_trace import RawEventKind

from tests.interpreter._fixtures import (
    make_event,
    make_fixture_trace,
    save_button,
    text_input,
)


def _build_and_interpret(project: Path):
    """Run the full record→interpret pipeline against a synthetic trace."""
    project.mkdir(parents=True, exist_ok=True)
    evidence = EvidenceStore(project)

    trace = make_fixture_trace(
        [
            make_event(0, RawEventKind.NAVIGATION, offset_ms=0),
            make_event(
                1, RawEventKind.INPUT, offset_ms=500, target=text_input("Name")
            ),
            make_event(
                2,
                RawEventKind.CHANGE,
                offset_ms=700,
                target=text_input("Name", value="Acme"),
            ),
            make_event(
                3,
                RawEventKind.INPUT,
                offset_ms=2500,
                target=text_input("Email"),
            ),
            make_event(
                4,
                RawEventKind.CHANGE,
                offset_ms=2700,
                target=text_input("Email", value="hi@acme.com"),
            ),
            make_event(5, RawEventKind.CLICK, offset_ms=4000, target=save_button()),
        ]
    )
    write_trace(trace, project)

    pipeline = InterpreterPipeline(
        evidence_store=evidence,
        gateway=LLMGateway(provider=MockLLMProvider()),
    )
    return pipeline.run(trace, project_dir=project)


def test_discovery_produces_entities_and_fields(tmp_path: Path) -> None:
    project = tmp_path / "project"
    interp = _build_and_interpret(project)

    builder = DomainModelBuilder(project_dir=project)
    result = builder.build(interpretation_ids=[interp.manifest.interpretation_id])

    dm = result.domain_model
    assert dm.id.startswith("dm_")
    assert result.loaded_manifest_count == 1
    assert result.loaded_action_count == len(interp.actions)

    # All actions point at the same URL → exactly one entity.
    assert len(dm.entities) == 1
    assert dm.entities[0].url_pattern == "https://example.com/app"

    # Two distinct fields (Name, Email) on that entity.
    assert len(dm.fields) == 2
    labels = {f.canonical_name for f in dm.fields}
    assert labels == {"Name", "Email"}

    # On-disk file present.
    assert result.domain_model_path.exists()
    assert result.domain_model_path.name == f"{dm.id}.json"


def test_discovery_is_deterministic_across_re_runs(tmp_path: Path) -> None:
    """Re-running discovery on the same inputs must produce the same dm_ id."""
    project = tmp_path / "project"
    interp = _build_and_interpret(project)

    builder = DomainModelBuilder(project_dir=project)
    a = builder.build(interpretation_ids=[interp.manifest.interpretation_id])
    b = builder.build(interpretation_ids=[interp.manifest.interpretation_id])

    # `created_at` is captured at build time and is part of the hashed
    # payload, so the two ids will differ ONLY by that field. Strip it
    # and verify the rest of the content is byte-identical.
    da = SchemaRegistry.dump(a.domain_model)
    db = SchemaRegistry.dump(b.domain_model)
    da.pop("id")
    db.pop("id")
    da.pop("created_at")
    db.pop("created_at")
    assert canonical_dumps(da) == canonical_dumps(db)


def test_discovery_round_trips_through_registry(tmp_path: Path) -> None:
    project = tmp_path / "project"
    interp = _build_and_interpret(project)

    builder = DomainModelBuilder(project_dir=project)
    result = builder.build(interpretation_ids=[interp.manifest.interpretation_id])

    loaded = SchemaRegistry.load_path(
        "DomainModelVersion", result.domain_model_path
    )
    assert loaded.id == result.domain_model.id
    assert len(loaded.entities) == len(result.domain_model.entities)
    assert len(loaded.fields) == len(result.domain_model.fields)
    assert loaded.fact_count == result.domain_model.fact_count
