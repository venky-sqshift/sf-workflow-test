"""Bundling heuristics."""

from __future__ import annotations

from workflow_intel.interpreter.bundling import bundle_events
from workflow_intel.schemas.raw_trace import RawEventKind

from tests.interpreter._fixtures import (
    make_event,
    make_fixture_trace,
    save_button,
    text_input,
)


def test_input_change_collapse_to_single_bundle() -> None:
    target = text_input("Name", value="Acme")
    trace = make_fixture_trace(
        [
            make_event(0, RawEventKind.INPUT, offset_ms=0, target=text_input("Name")),
            make_event(1, RawEventKind.INPUT, offset_ms=100, target=text_input("Name")),
            make_event(2, RawEventKind.INPUT, offset_ms=200, target=text_input("Name")),
            make_event(3, RawEventKind.CHANGE, offset_ms=350, target=target),
        ]
    )
    result = bundle_events(trace)
    assert len(result.bundles) == 1
    bundle = result.bundles[0]
    assert bundle.primary.kind == RawEventKind.CHANGE
    assert len(bundle.events) == 4


def test_separate_targets_do_not_collapse() -> None:
    trace = make_fixture_trace(
        [
            make_event(0, RawEventKind.INPUT, offset_ms=0, target=text_input("Name")),
            make_event(1, RawEventKind.INPUT, offset_ms=50, target=text_input("Email")),
        ]
    )
    result = bundle_events(trace)
    assert len(result.bundles) == 2


def test_click_attaches_following_network_and_navigation() -> None:
    trace = make_fixture_trace(
        [
            make_event(0, RawEventKind.CLICK, offset_ms=0, target=save_button()),
            make_event(1, RawEventKind.NETWORK_REQUEST, offset_ms=80),
            make_event(2, RawEventKind.NETWORK_RESPONSE, offset_ms=420),
            make_event(3, RawEventKind.NAVIGATION, offset_ms=600),
        ]
    )
    result = bundle_events(trace)
    assert len(result.bundles) == 1
    bundle = result.bundles[0]
    assert bundle.primary.kind == RawEventKind.CLICK
    assert len(bundle.events) == 4


def test_orphan_network_events_are_dropped() -> None:
    trace = make_fixture_trace(
        [
            make_event(0, RawEventKind.NETWORK_REQUEST, offset_ms=0),
            make_event(1, RawEventKind.NETWORK_RESPONSE, offset_ms=200),
        ]
    )
    result = bundle_events(trace)
    assert result.bundles == []
    assert result.dropped_orphan_network == 2


def test_window_boundary_breaks_bundle() -> None:
    trace = make_fixture_trace(
        [
            make_event(0, RawEventKind.INPUT, offset_ms=0, target=text_input("Name")),
            make_event(1, RawEventKind.INPUT, offset_ms=5000, target=text_input("Name")),
        ]
    )
    result = bundle_events(trace)
    assert len(result.bundles) == 2
