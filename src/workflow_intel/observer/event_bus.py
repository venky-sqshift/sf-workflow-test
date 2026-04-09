"""In-memory event bus.

Collects RawEvent instances in monotonic sequence order. The recorder owns
one EventBus per RecordingSession. The bus is intentionally simple — no
threading complexity, no backpressure — because Playwright's sync API
delivers events on a single thread.
"""

from __future__ import annotations

import threading

from workflow_intel.schemas.raw_trace import RawEvent


class EventBus:
    def __init__(self) -> None:
        self._events: list[RawEvent] = []
        self._seq = 0
        self._lock = threading.Lock()

    def next_sequence(self) -> int:
        with self._lock:
            n = self._seq
            self._seq += 1
            return n

    def append(self, event: RawEvent) -> None:
        with self._lock:
            self._events.append(event)

    def snapshot(self) -> list[RawEvent]:
        """Return a copy of the events captured so far."""
        with self._lock:
            return list(self._events)

    def __len__(self) -> int:
        with self._lock:
            return len(self._events)
