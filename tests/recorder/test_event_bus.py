"""EventBus smoke tests."""

from __future__ import annotations

from datetime import datetime, timezone

from workflow_intel.observer.event_bus import EventBus
from workflow_intel.schemas.raw_trace import RawEvent, RawEventKind


def _ev(seq: int) -> RawEvent:
    return RawEvent(
        sequence=seq,
        kind=RawEventKind.CLICK,
        timestamp=datetime.now(timezone.utc),
    )


def test_event_bus_appends_and_snapshots() -> None:
    bus = EventBus()
    assert len(bus) == 0
    bus.append(_ev(0))
    bus.append(_ev(1))
    snap = bus.snapshot()
    assert len(snap) == 2
    assert [e.sequence for e in snap] == [0, 1]


def test_event_bus_sequence_is_monotonic() -> None:
    bus = EventBus()
    seqs = [bus.next_sequence() for _ in range(5)]
    assert seqs == [0, 1, 2, 3, 4]
