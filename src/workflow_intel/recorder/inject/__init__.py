"""Loads observer.js as a package resource."""

from __future__ import annotations

from pathlib import Path

_OBSERVER_JS_PATH = Path(__file__).parent / "observer.js"


def load_observer_js() -> str:
    return _OBSERVER_JS_PATH.read_text(encoding="utf-8")
