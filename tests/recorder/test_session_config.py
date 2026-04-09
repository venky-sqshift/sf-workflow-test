"""RecordingSession accepts pierce_shadow_dom and storage_state_path."""

from __future__ import annotations

from pathlib import Path

from workflow_intel.evidence.store import EvidenceStore
from workflow_intel.recorder.session import RecordingSession


def test_session_defaults_pierce_shadow_dom_false(tmp_path: Path) -> None:
    project = tmp_path / "p"
    project.mkdir()
    s = RecordingSession(
        url="https://example.com",
        name="x",
        adapter_name="generic_web",
        evidence_store=EvidenceStore(project),
        headed=False,
    )
    assert s.pierce_shadow_dom is False
    assert s.storage_state_path is None


def test_session_accepts_pierce_shadow_dom_flag(tmp_path: Path) -> None:
    project = tmp_path / "p"
    project.mkdir()
    s = RecordingSession(
        url="https://example.com",
        name="x",
        adapter_name="salesforce_lightning",
        evidence_store=EvidenceStore(project),
        headed=False,
        pierce_shadow_dom=True,
    )
    assert s.pierce_shadow_dom is True


def test_session_accepts_storage_state_path(tmp_path: Path) -> None:
    project = tmp_path / "p"
    project.mkdir()
    auth_file = project / "auth" / "sf.json"
    s = RecordingSession(
        url="https://example.com",
        name="x",
        adapter_name="salesforce_lightning",
        evidence_store=EvidenceStore(project),
        headed=False,
        storage_state_path=auth_file,
    )
    assert s.storage_state_path == auth_file
