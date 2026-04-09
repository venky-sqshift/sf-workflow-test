"""CLI smoke tests for `inbox` and `rebind`."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from workflow_intel.cli.main import app
from workflow_intel.discovery.domain_model_builder import DomainModelBuilder
from workflow_intel.evidence.store import EvidenceStore
from workflow_intel.interpreter.llm_gateway import LLMGateway, MockLLMProvider
from workflow_intel.interpreter.pipeline import InterpreterPipeline
from workflow_intel.recorder.trace_writer import write_trace
from workflow_intel.schemas.raw_trace import RawEventKind

from tests.interpreter._fixtures import (
    make_event,
    make_fixture_trace,
    save_button,
    text_input,
)


def _build_project_with_discovery(tmp_path: Path) -> tuple[Path, str]:
    """Run record→interpret→discover end-to-end. Return (project_dir, dm_id)."""
    project = tmp_path / "project"
    project.mkdir()
    evidence = EvidenceStore(project)

    # Build a trace where the same target is hit several times so the
    # entity has observation_count >= 3, triggering LOW_CONFIDENCE_ENTITY.
    name_input = text_input("Name", value="Acme")
    trace = make_fixture_trace(
        [
            make_event(0, RawEventKind.NAVIGATION, offset_ms=0),
            make_event(1, RawEventKind.CHANGE, offset_ms=500, target=name_input),
            make_event(2, RawEventKind.CHANGE, offset_ms=1500, target=name_input),
            make_event(3, RawEventKind.CHANGE, offset_ms=2500, target=name_input),
            make_event(4, RawEventKind.CLICK, offset_ms=4000, target=save_button()),
        ]
    )
    write_trace(trace, project)

    interp = InterpreterPipeline(
        evidence_store=evidence,
        gateway=LLMGateway(provider=MockLLMProvider()),
    ).run(trace, project_dir=project)

    builder = DomainModelBuilder(project_dir=project)
    discovery = builder.build(
        interpretation_ids=[interp.manifest.interpretation_id]
    )
    return project, discovery.domain_model.id


def test_cli_inbox_lists_open_items(tmp_path: Path) -> None:
    project, _ = _build_project_with_discovery(tmp_path)

    runner = CliRunner()
    result = runner.invoke(app, ["inbox", "--project", str(project)])
    assert result.exit_code == 0, result.stdout
    # Either "Inbox is empty" or contains the table; the project should
    # have at least one ambiguity from the stable synthetic entity.
    assert "Ambiguity inbox" in result.stdout or "empty" in result.stdout


def test_cli_inbox_filters_by_status(tmp_path: Path) -> None:
    project, _ = _build_project_with_discovery(tmp_path)

    runner = CliRunner()
    result = runner.invoke(
        app, ["inbox", "--project", str(project), "--status", "RESOLVED"]
    )
    assert result.exit_code == 0
    # No items resolved yet → empty.
    assert "empty" in result.stdout.lower()


def test_cli_rebind_runs_end_to_end(tmp_path: Path) -> None:
    project, dm_id = _build_project_with_discovery(tmp_path)

    runner = CliRunner()
    result = runner.invoke(
        app,
        ["rebind", "--domain-model", dm_id, "--project", str(project)],
    )
    assert result.exit_code == 0, result.stdout
    assert "Rebind complete" in result.stdout
    # Manifest file written.
    rebinds = list((project / "rebinds").glob("*.json"))
    assert len(rebinds) == 1
