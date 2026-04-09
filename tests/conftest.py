"""Shared pytest configuration and fixtures."""

from __future__ import annotations

import sys
from pathlib import Path

# Make `src/` importable without an installed package, so the test suite
# can run via `pytest` directly even before `pip install -e .`.
_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
