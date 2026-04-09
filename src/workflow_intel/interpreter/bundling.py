"""Event bundling — group RawEvents into candidate user actions.

Heuristics (v0, deliberately simple):

  1. NAVIGATION on its own → one bundle.
  2. INPUT/CHANGE on the same target within `MERGE_WINDOW_MS` collapse
     into one bundle. Multiple throttled INPUTs collapse the same way.
     If a CHANGE is present, it becomes the primary.
  3. CLICK or SUBMIT becomes a bundle. Any NETWORK_REQUEST,
     NETWORK_RESPONSE, or NAVIGATION events that follow within
     `MERGE_WINDOW_MS` are attached as supporting evidence.
  4. Standalone NETWORK_REQUEST/NETWORK_RESPONSE events that have no
     preceding UI event in the window are dropped (background traffic).
  5. KEYDOWN events are treated as CLICK-like for bundling purposes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Optional

from workflow_intel.schemas.raw_trace import (
    ElementInfo,
    RawEvent,
    RawEventKind,
    RawTrace,
)
from workflow_intel.schemas.refs import EvidenceRef

# Maximum gap between events to be considered part of the same user action.
MERGE_WINDOW_MS: int = 1500

_UI_KINDS = {
    RawEventKind.CLICK,
    RawEventKind.INPUT,
    RawEventKind.CHANGE,
    RawEventKind.SUBMIT,
    RawEventKind.KEYDOWN,
}
_INPUT_KINDS = {RawEventKind.INPUT, RawEventKind.CHANGE}
_CLICKLIKE_KINDS = {RawEventKind.CLICK, RawEventKind.SUBMIT}
_NET_KINDS = {RawEventKind.NETWORK_REQUEST, RawEventKind.NETWORK_RESPONSE}


@dataclass
class Bundle:
    """One candidate user action."""

    bundle_id: str
    raw_event_indices: list[int]
    events: list[RawEvent]
    primary: RawEvent
    evidence_refs: list[EvidenceRef] = field(default_factory=list)

    @property
    def target(self) -> Optional[ElementInfo]:
        return self.primary.target

    @property
    def primary_url(self) -> Optional[str]:
        return self.primary.url

    @property
    def supporting(self) -> list[RawEvent]:
        return [e for e in self.events if e is not self.primary]


@dataclass
class BundlingResult:
    bundles: list[Bundle]
    dropped_orphan_network: int
    warnings: list[str] = field(default_factory=list)


def bundle_events(trace: RawTrace) -> BundlingResult:
    events = trace.events
    n = len(events)
    bundles: list[Bundle] = []
    dropped = 0
    warnings: list[str] = []

    i = 0
    while i < n:
        e = events[i]

        if e.kind == RawEventKind.NAVIGATION:
            bundles.append(_make_bundle([i], events, primary_index=i))
            i += 1
            continue

        if e.kind in _UI_KINDS:
            j, primary_idx = _extend_ui_bundle(events, start=i)
            bundles.append(
                _make_bundle(list(range(i, j)), events, primary_index=primary_idx)
            )
            i = j
            continue

        if e.kind in _NET_KINDS:
            dropped += 1
            i += 1
            continue

        warnings.append(f"Unhandled event kind at index {i}: {e.kind}")
        i += 1

    return BundlingResult(
        bundles=bundles, dropped_orphan_network=dropped, warnings=warnings
    )


def _make_bundle(
    indices: list[int], events: list[RawEvent], primary_index: int
) -> Bundle:
    selected = [events[i] for i in indices]
    primary = events[primary_index]
    bundle_id = f"bundle_{indices[0]}_{indices[-1]}"
    refs: list[EvidenceRef] = []
    seen: set[str] = set()
    for ev in selected:
        for ref in ev.evidence_refs:
            if ref.blob_id not in seen:
                seen.add(ref.blob_id)
                refs.append(ref)
    return Bundle(
        bundle_id=bundle_id,
        raw_event_indices=list(indices),
        events=selected,
        primary=primary,
        evidence_refs=refs,
    )


def _extend_ui_bundle(events: list[RawEvent], *, start: int) -> tuple[int, int]:
    """Walk forward from `start` collecting events into a UI bundle.

    Returns (next_index, primary_index).
    """
    n = len(events)
    start_event = events[start]
    primary_idx = start

    j = start + 1

    if start_event.kind in _INPUT_KINDS:
        target_fp = _target_fingerprint(start_event.target)
        anchor_event = start_event
        while j < n:
            nxt = events[j]
            if nxt.kind not in _INPUT_KINDS:
                break
            if not _within_window(anchor_event, nxt):
                break
            if _target_fingerprint(nxt.target) != target_fp:
                break
            if nxt.kind == RawEventKind.CHANGE:
                primary_idx = j
            elif (
                primary_idx == start
                and start_event.kind == RawEventKind.INPUT
            ):
                primary_idx = j
            anchor_event = nxt
            j += 1
        return j, primary_idx

    if start_event.kind in _CLICKLIKE_KINDS or start_event.kind == RawEventKind.KEYDOWN:
        anchor_event = start_event
        while j < n:
            nxt = events[j]
            if nxt.kind in (
                RawEventKind.NETWORK_REQUEST,
                RawEventKind.NETWORK_RESPONSE,
                RawEventKind.NAVIGATION,
            ):
                if _within_window(anchor_event, nxt):
                    j += 1
                    continue
            break
        return j, primary_idx

    return j, primary_idx


def _within_window(a: RawEvent, b: RawEvent) -> bool:
    delta = b.timestamp - a.timestamp
    if delta < timedelta(0):
        delta = -delta
    return delta <= timedelta(milliseconds=MERGE_WINDOW_MS)


def _target_fingerprint(target: Optional[ElementInfo]) -> Optional[str]:
    if target is None:
        return None
    return "|".join(
        [
            target.tag or "",
            target.id or "",
            target.name or "",
            target.type or "",
            target.aria_label or "",
            target.role or "",
        ]
    )
