"""Integration test: shadow DOM piercing in a real Playwright browser.

Marked `integration` so it does NOT run in `make test`. Run with:
    pytest -m integration tests/recorder/test_shadow_dom_integration.py

Requires Chromium installed (`playwright install chromium`).

The test loads a static HTML page that mimics the LWC pattern: a custom
element with an open shadow root containing a button and an input. It
then dispatches click and input events INSIDE the shadow root and
verifies the recorder captured both via the piercing mechanism.

Without piercing the same fixture should capture the click (it's a
composed event that bubbles to document) but might miss synthetic
inputs depending on browser. With piercing both must be captured.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from workflow_intel.evidence.store import EvidenceStore
from workflow_intel.recorder.session import RecordingSession
from workflow_intel.schemas.raw_trace import RawEventKind

pytestmark = pytest.mark.integration


SHADOW_DOM_FIXTURE_HTML = """<!doctype html>
<html>
<head><title>Shadow DOM fixture</title></head>
<body>
  <h1>Shadow DOM fixture</h1>
  <custom-card></custom-card>

  <script>
    class CustomCard extends HTMLElement {
      constructor() {
        super();
        const root = this.attachShadow({ mode: 'open' });
        root.innerHTML = `
          <div>
            <input id="shadow-input" type="text" name="shadow-name" aria-label="Shadow Name" />
            <button id="shadow-btn" type="button">Shadow Save</button>
          </div>
        `;
        // Inside the shadow root, dispatch click and input events
        // when the document signals via window.__fixture_trigger().
        const btn = root.getElementById('shadow-btn');
        const inp = root.getElementById('shadow-input');
        window.__fixture_trigger = function () {
          inp.value = 'hello';
          inp.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
          inp.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
          btn.click();
        };
      }
    }
    customElements.define('custom-card', CustomCard);
  </script>
</body>
</html>
"""


def _serve_html(tmp_path: Path) -> str:
    fixture = tmp_path / "shadow.html"
    fixture.write_text(SHADOW_DOM_FIXTURE_HTML, encoding="utf-8")
    return f"file://{fixture}"


def _run_session(
    *, url: str, project: Path, pierce: bool
) -> list:
    """Start a recording, trigger fixture events, return captured events."""
    project.mkdir(parents=True, exist_ok=True)
    evidence = EvidenceStore(project)

    session = RecordingSession(
        url=url,
        name="shadow-fixture",
        adapter_name="generic_web",
        evidence_store=evidence,
        headed=False,  # headless for CI
        capture_screenshots=False,
        pierce_shadow_dom=pierce,
    )
    session.start()
    try:
        # Pump until the page is ready, then trigger the fixture events.
        session.pump(200)
        session._handles.page.evaluate("window.__fixture_trigger()")  # noqa: SLF001
        # Pump several times so all queued events drain back to Python.
        for _ in range(5):
            session.pump(100)
    finally:
        session.stop()
    trace = session.finalize()
    session.close()
    return trace.events


def test_pierce_shadow_dom_captures_inputs_inside_shadow_root(
    tmp_path: Path,
) -> None:
    url = _serve_html(tmp_path)
    project = tmp_path / "project"
    events = _run_session(url=url, project=project, pierce=True)

    kinds = [e.kind for e in events]
    # We expect at least one INPUT (from the dispatched input event),
    # one CHANGE, and one CLICK (from btn.click()).
    assert RawEventKind.INPUT in kinds, f"no INPUT captured: {kinds}"
    assert RawEventKind.CHANGE in kinds, f"no CHANGE captured: {kinds}"
    assert RawEventKind.CLICK in kinds, f"no CLICK captured: {kinds}"


def test_no_pierce_still_captures_composed_events(tmp_path: Path) -> None:
    """Even without piercing, composed events that escape the shadow
    root via dispatchEvent({composed: true}) reach the document
    listener and should be captured."""
    url = _serve_html(tmp_path)
    project = tmp_path / "project"
    events = _run_session(url=url, project=project, pierce=False)

    kinds = [e.kind for e in events]
    # Composed events with bubbles+composed reach document. CLICK
    # synthesized by btn.click() is also composed by default.
    assert RawEventKind.CLICK in kinds
