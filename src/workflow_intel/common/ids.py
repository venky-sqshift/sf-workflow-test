"""Opaque identifiers (ULIDs) for sessions, runs, recordings."""

from __future__ import annotations

from ulid import ULID


def new_recording_id() -> str:
    """Return a fresh ULID string suitable for use as a recording_id."""
    return str(ULID())


def new_run_id() -> str:
    """Return a fresh ULID string suitable for use as a run_id."""
    return str(ULID())
