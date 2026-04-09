"""Shared test fixtures for interpreter tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from workflow_intel.interpreter.bundling import Bundle
from workflow_intel.schemas.raw_trace import (
    ElementInfo,
    FrameContext,
    RawEvent,
    RawEventKind,
    RawTrace,
    build_raw_trace,
)

BASE_TS = datetime(2026, 4, 8, 12, 0, 0, tzinfo=timezone.utc)
RECORDING_ID = "01HXYZ0123456789ABCDEFGHJK"


def make_event(
    seq: int,
    kind: RawEventKind,
    *,
    offset_ms: int = 0,
    target: Optional[ElementInfo] = None,
    url: str = "https://example.com/app",
) -> RawEvent:
    return RawEvent(
        sequence=seq,
        kind=kind,
        timestamp=BASE_TS + timedelta(milliseconds=offset_ms),
        url=url,
        frame=FrameContext(frame_url=url, is_main_frame=True),
        target=target,
    )


def text_input(name: str = "Name", value: str = "") -> ElementInfo:
    return ElementInfo(
        tag="input",
        name=name,
        type="text",
        aria_label=name,
        value=value,
        attributes={"name": name, "type": "text"},
    )


def save_button() -> ElementInfo:
    return ElementInfo(
        tag="button",
        role="button",
        aria_label="Save",
        text="Save",
        attributes={"type": "button", "title": "Save"},
    )


def make_bundle(*events: RawEvent) -> Bundle:
    return Bundle(
        bundle_id="bundle_test",
        raw_event_indices=list(range(len(events))),
        events=list(events),
        primary=events[0],
    )


def make_fixture_trace(events: list[RawEvent]) -> RawTrace:
    return build_raw_trace(
        recording_id=RECORDING_ID,
        name="fixture",
        adapter_name="generic_web",
        start_url="https://example.com/app",
        started_at=BASE_TS,
        ended_at=BASE_TS + timedelta(seconds=10),
        events=events,
        evidence_manifest=[],
    )
