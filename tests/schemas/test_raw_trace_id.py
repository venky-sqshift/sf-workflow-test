"""RawTrace id determinism + registry round-trip."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from workflow_intel.registry.schema_registry import SchemaRegistry
from workflow_intel.schemas.raw_trace import (
    ElementInfo,
    RawEvent,
    RawEventKind,
    RawTrace,
    build_raw_trace,
)


def _make_trace(name: str = "test") -> RawTrace:
    t0 = datetime(2026, 4, 8, 12, 0, 0, tzinfo=timezone.utc)
    t1 = t0 + timedelta(seconds=60)
    events = [
        RawEvent(
            sequence=0,
            kind=RawEventKind.CLICK,
            timestamp=t0,
            url="https://example.com",
            target=ElementInfo(tag="button", text="Save"),
        )
    ]
    return build_raw_trace(
        recording_id="01HXYZ0123456789ABCDEFGHJK",
        name=name,
        adapter_name="generic_web",
        start_url="https://example.com",
        started_at=t0,
        ended_at=t1,
        events=events,
        evidence_manifest=[],
    )


def test_raw_trace_id_is_content_addressed() -> None:
    a = _make_trace("test")
    b = _make_trace("test")
    assert a.id == b.id
    assert a.id.startswith("rt_")


def test_raw_trace_id_changes_on_content_change() -> None:
    a = _make_trace("a")
    b = _make_trace("b")
    assert a.id != b.id


def test_raw_trace_roundtrips_through_registry() -> None:
    trace = _make_trace()
    dumped = SchemaRegistry.dump(trace)
    loaded = SchemaRegistry.load("RawTrace", dumped)
    assert loaded.id == trace.id
