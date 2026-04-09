"""Injectable clock. All timestamps in Workflow Intel go through this module."""

from __future__ import annotations

from datetime import datetime, timezone


def now_utc() -> datetime:
    """Return the current time in UTC, microsecond precision, tz-aware."""
    return datetime.now(timezone.utc)
