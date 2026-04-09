"""End-to-end pipeline + CLI smoke."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from workflow_intel.cli.main import app
from workflow_intel.evidence.store import EvidenceStore
from workflow_intel.interpreter.llm_gateway import LLMGateway, MockLLMProvider
from workflow_intel.interpreter.pipeline import (
    InterpreterPipeline,
    _raw_event_id,
)
from workflow_intel.recorder.trace_writer import write_trace
from workflow_intel.registry.schema_registry import SchemaRegistry
from workflow_intel.schemas.raw_trace import RawEvent, RawEventKind
from workflow_intel.schemas.semantic_action import Intent

from tests.interpreter._fixtures import (
    make_event,
    make_fixture_trace,
    save_button,
    text_input,
)


def _build_trace():
    return make_fixture_trace(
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
            make_event(3, RawEventKind.CLICK, offset_ms=1500, target=save_button()),
            make_event(4, RawEventKind.NETWORK_RESPONSE, offset_ms=1900),
        ]
    )


def test_pipeline_end_to_end(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    evidence = EvidenceStore(project)

    trace = _build_trace()
    write_trace(trace, project)

    pipeline = InterpreterPipeline(
        evidence_store=evidence,
        gateway=LLMGateway(provider=MockLLMProvider()),
    )
    result = pipeline.run(trace, project_dir=project)

    assert len(result.actions) >= 3
    intents = {a.intent for a in result.actions}
    assert Intent.NAVIGATE in intents
    assert Intent.SET_FIELD in intents
    assert Intent.SUBMIT in intents

    for path in result.action_paths:
        loaded = SchemaRegistry.load_path("SemanticAction", path)
        assert loaded.id.startswith("sa_")

    manifest = SchemaRegistry.load_path(
        "InterpretationManifest", result.manifest_path
    )
    assert len(manifest.semantic_action_ids) == len(result.actions)
    assert manifest.raw_trace_id == trace.id
    assert manifest.raw_event_count == len(trace.events)


def test_raw_event_id_is_timestamp_independent() -> None:
    """v0.6.1 fix: _raw_event_id must NOT include timestamp in payload."""
    from datetime import datetime, timezone

    e1 = RawEvent(
        sequence=7,
        kind=RawEventKind.CLICK,
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    e2 = RawEvent(
        sequence=7,
        kind=RawEventKind.CLICK,
        timestamp=datetime(2099, 12, 31, tzinfo=timezone.utc),
    )
    trace_id = "rt_" + "0" * 32
    assert _raw_event_id(trace_id, e1) == _raw_event_id(trace_id, e2)
    assert _raw_event_id(trace_id, e1).startswith("rv_")


def test_cli_interpret_smoke(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    trace = _build_trace()
    trace_path = write_trace(trace, project)

    runner = CliRunner()
    result = runner.invoke(
        app,
        ["interpret", "--trace", str(trace_path), "--project", str(project)],
    )
    assert result.exit_code == 0, result.stdout
    assert "Interpretation complete" in result.stdout

    manifests = list((project / "interpretations").glob("*.json"))
    assert len(manifests) == 1

    actions = list((project / "semantic_actions").glob("sa_*.json"))
    assert len(actions) >= 1
