"""Playwright browser launcher. Thin wrapper, no orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional


@dataclass
class BrowserHandles:
    playwright: Any
    browser: Any
    context: Any
    page: Any


def launch_chromium(
    headed: bool = True,
    storage_state_path: Optional[Path] = None,
) -> BrowserHandles:
    """Launch Chromium and return handles.

    Uses Playwright's sync API. The caller is responsible for closing.

    If `storage_state_path` is given and the file exists, the new
    context is initialized with the cookies and localStorage saved
    there. This is how `record --auth <name>` skips the login flow.
    """
    from playwright.sync_api import sync_playwright

    pw = sync_playwright().start()
    browser = pw.chromium.launch(headless=not headed)

    context_kwargs: dict[str, Any] = {
        "viewport": {"width": 1440, "height": 900},
        "ignore_https_errors": True,
    }
    if storage_state_path is not None and storage_state_path.exists():
        context_kwargs["storage_state"] = str(storage_state_path)

    context = browser.new_context(**context_kwargs)
    page = context.new_page()
    return BrowserHandles(playwright=pw, browser=browser, context=context, page=page)


def save_storage_state(handles: BrowserHandles, path: Path) -> None:
    """Persist the browser context's cookies and localStorage to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handles.context.storage_state(path=str(path))


def shutdown(handles: BrowserHandles) -> None:
    """Tear down Playwright handles aggressively.

    We deliberately SKIP `context.close()` because on busy pages
    (Salesforce Lightning, anything with long-polling XHRs) it hangs
    waiting for in-flight requests to drain. `browser.close()` is more
    aggressive — it terminates the browser process directly, which
    closes the context implicitly.

    For a recording session that has already persisted its trace,
    aggressive teardown is the right call: the artifact is safe and
    we just want to release resources.
    """
    try:
        handles.browser.close()
    except Exception:
        pass
    try:
        handles.playwright.stop()
    except Exception:
        pass
