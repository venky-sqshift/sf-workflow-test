"""RecordingSession — orchestrates the browser, observer, and event capture.

Lifecycle:
    session = RecordingSession(...)
    session.start()
    # ...user interacts with the browser...
    session.stop()
    trace = session.finalize()

Network capture model (three distinct hooks):
    _on_request()        — fires when a request is dispatched. Emits a
                           NETWORK_REQUEST RawEvent for xhr/fetch/document.
    _on_response()       — fires when a response is received. Emits a
                           NETWORK_RESPONSE RawEvent and stores xhr/fetch
                           response bodies as evidence (best effort).
    _on_request_failed() — fires when a request fails (DNS, abort, etc.).
                           Emits a NETWORK_REQUEST RawEvent with status=None
                           and payload.failure populated.

Frame context for network events is derived from `request.frame` whenever
Playwright exposes it. The request URL is NOT used as the frame URL — those
are different things. See `_frame_context_for_request` for the resolution
rules and the fallback used when frame info is unavailable.

Popup/new-page handling is minimal: when a new Page is created in the
context (e.g. window.open, target=_blank), we attach the same listeners
so its events are captured into the same RawTrace. Multi-page workflows
are NOT first-class concepts yet.

Screenshot capture is controlled by `capture_screenshots`. When False,
no screenshots are taken and no SCREENSHOT evidence blobs are written.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from workflow_intel.common.clock import now_utc
from workflow_intel.common.ids import new_recording_id
from workflow_intel.evidence.store import EvidenceStore
from workflow_intel.observer.event_bus import EventBus
from workflow_intel.recorder.browser import (
    BrowserHandles,
    launch_chromium,
    shutdown,
)
from workflow_intel.recorder.inject import load_observer_js
from workflow_intel.schemas.raw_trace import (
    ElementInfo,
    FrameContext,
    NetworkInfo,
    RawEvent,
    RawEventKind,
    RawTrace,
    build_raw_trace,
)
from workflow_intel.schemas.refs import EvidenceRef

log = logging.getLogger(__name__)

# Resource types whose response bodies we attempt to capture as evidence.
_NET_BODY_KINDS = {"xhr", "fetch"}

# Resource types we record as NETWORK_REQUEST/RESPONSE events at all.
_NET_EVENT_KINDS = {"xhr", "fetch", "document"}


class RecordingSession:
    def __init__(
        self,
        *,
        url: str,
        name: str,
        adapter_name: str,
        evidence_store: EvidenceStore,
        headed: bool = True,
        capture_screenshots: bool = True,
        pierce_shadow_dom: bool = False,
        storage_state_path: "Optional[Path]" = None,
    ) -> None:
        self.url = url
        self.name = name
        self.adapter_name = adapter_name
        self.evidence = evidence_store
        self.headed = headed
        self.capture_screenshots = capture_screenshots
        self.pierce_shadow_dom = pierce_shadow_dom
        self.storage_state_path = storage_state_path

        self.recording_id: str = new_recording_id()
        self.event_bus = EventBus()
        self.started_at: Optional[datetime] = None
        self.ended_at: Optional[datetime] = None

        self._handles: Optional[BrowserHandles] = None
        # `_active_page` tracks the page the user is currently looking at.
        # On every framenavigated / new-page event we update it. The
        # original page in `_handles.page` stays as the launch reference.
        # `pump()` and `_safe_screenshot()` operate on `_active_page`.
        self._active_page: Optional[Any] = None
        # Tracks pages we've already attached listeners to so we don't
        # double-bind handlers when popups or redirects re-fire `page`
        # events.
        self._attached_pages: set[int] = set()
        self._stopped = False
        # `_stopping` is set the moment stop() is called and is checked by
        # every event handler. It prevents in-flight callbacks (especially
        # `_on_response`, which calls the blocking `response.body()`) from
        # doing slow I/O against a context that's about to close. This is
        # the difference between a clean shutdown and a multi-second hang
        # on busy pages like Salesforce Lightning.
        self._stopping = False

    # ---- lifecycle -----------------------------------------------------------

    def start(self) -> None:
        if self._handles is not None:
            raise RuntimeError("RecordingSession.start() called twice")

        self._handles = launch_chromium(
            headed=self.headed,
            storage_state_path=self.storage_state_path,
        )
        ctx = self._handles.context

        # Configure observer.js BEFORE it runs. The first init script
        # sets `window.__wfi_config` so the observer's IIFE can read it.
        config_js = (
            "window.__wfi_config = {"
            f"  pierce_shadow_dom: {'true' if self.pierce_shadow_dom else 'false'}"
            "};"
        )
        ctx.add_init_script(config_js)

        # Inject observer into every page/frame BEFORE any navigation.
        ctx.add_init_script(load_observer_js())

        # Bind the JS-callable function. Context-level so it persists across
        # navigations and across newly opened pages in the same context.
        ctx.expose_function("__wfi_emit", self._on_client_event)

        # Attach listeners to the primary page and mark it active.
        self._attach_page_listeners(self._handles.page)
        self._active_page = self._handles.page

        # Minimal popup/new-page awareness: attach the same listeners to any
        # subsequently opened page in this context.
        ctx.on("page", self._on_new_page)

        self.started_at = now_utc()

        # Initial navigation. The observer init-script will run automatically.
        self._handles.page.goto(self.url, wait_until="domcontentloaded")
        log.info(
            "Recording started: %s -> %s (pierce_shadow_dom=%s, auth=%s)",
            self.recording_id,
            self.url,
            self.pierce_shadow_dom,
            "yes" if self.storage_state_path else "no",
        )

    def pump(self, timeout_ms: int = 100) -> None:
        """Give Playwright a chance to deliver buffered JS-side events.

        Pumps the currently-active page (which may have been replaced
        by a navigation since `start()`). Falls back to the launch page
        if the active reference is stale.
        """
        if self._handles is None:
            return
        page = self._active_page or self._handles.page
        try:
            page.wait_for_timeout(timeout_ms)
        except Exception as e:
            log.debug("pump failed: %s", e)
            # Active page may have been closed; try the launch page next.
            if page is not self._handles.page:
                try:
                    self._handles.page.wait_for_timeout(timeout_ms)
                except Exception:
                    pass

    def stop(self) -> None:
        """Mark the session as stopped. Does NOT close the browser.

        After stop() returns, the session is in a state where:
          - `ended_at` is set
          - all event handlers no-op (the `_stopping` flag is checked)
          - `finalize()` can be called to materialize the RawTrace
          - `close()` should be called separately to tear down Playwright

        Splitting stop and close lets the CLI persist the trace artifact
        BEFORE attempting browser teardown. If teardown then hangs (which
        it can on busy pages), the trace is already safely on disk.
        """
        if self._stopped:
            return
        self._stopping = True
        self._stopped = True
        self.ended_at = now_utc()
        log.info(
            "Recording stopped: %s (%d events captured)",
            self.recording_id,
            len(self.event_bus),
        )

    def close(self) -> None:
        """Tear down Playwright handles. Safe to call multiple times.

        May briefly block on `context.close()` while Playwright drains
        in-flight requests; the `_stopping` flag short-circuits our event
        handlers so they don't add to the drain queue.
        """
        if self._handles is None:
            return
        shutdown(self._handles)
        self._handles = None
        log.info("Recording browser closed: %s", self.recording_id)

    def finalize(self) -> RawTrace:
        if self.started_at is None or self.ended_at is None:
            raise RuntimeError("RecordingSession.finalize() called before stop()")
        events = self.event_bus.snapshot()
        manifest: list[str] = []
        seen: set[str] = set()
        for ev in events:
            for ref in ev.evidence_refs:
                if ref.blob_id not in seen:
                    seen.add(ref.blob_id)
                    manifest.append(ref.blob_id)
        return build_raw_trace(
            recording_id=self.recording_id,
            name=self.name,
            adapter_name=self.adapter_name,
            start_url=self.url,
            started_at=self.started_at,
            ended_at=self.ended_at,
            events=events,
            evidence_manifest=manifest,
        )

    # ---- listener wiring -----------------------------------------------------

    def _attach_page_listeners(self, page: Any) -> None:
        """Attach the navigation/network listeners to a Page.

        Idempotent: a given page is only attached once. We track attached
        pages by `id(page)` because Playwright Page objects are not
        hashable in all wrapper versions.
        """
        page_key = id(page)
        if page_key in self._attached_pages:
            return
        self._attached_pages.add(page_key)
        page.on("framenavigated", self._on_framenavigated)
        page.on("request", self._on_request)
        page.on("response", self._on_response)
        page.on("requestfailed", self._on_request_failed)

    def _on_new_page(self, page: Any) -> None:
        """New page handler.

        Attaches listeners and marks the new page as active. This covers
        Salesforce-style flows where login → OTP → app each open in
        replacement contexts that fire `page` events on the BrowserContext.
        """
        try:
            log.info(
                "New page opened in context; attaching listeners and marking active."
            )
            self._attach_page_listeners(page)
            self._active_page = page
        except Exception as e:
            log.warning("Failed to attach listeners to new page: %s", e)

    # ---- event handlers ------------------------------------------------------

    def _on_client_event(self, payload: dict[str, Any]) -> None:
        """Called from JS via expose_function. Runs on the Playwright thread."""
        if self._stopping:
            return
        try:
            kind_str = payload.get("kind")
            if kind_str not in {e.value for e in RawEventKind}:
                return
            kind = RawEventKind(kind_str)

            target_dict = payload.get("target")
            target = ElementInfo.model_validate(target_dict) if target_dict else None

            evidence_refs: list[EvidenceRef] = []

            # Take a screenshot on action-bearing events. Best effort.
            # Skipped entirely when capture_screenshots is False.
            if (
                self.capture_screenshots
                and kind in (RawEventKind.CLICK, RawEventKind.SUBMIT)
                and self._handles is not None
            ):
                shot = self._safe_screenshot()
                if shot is not None:
                    evidence_refs.append(EvidenceRef(blob_id=shot, kind="SCREENSHOT"))

            event = RawEvent(
                sequence=self.event_bus.next_sequence(),
                kind=kind,
                timestamp=now_utc(),
                url=payload.get("url"),
                frame=FrameContext(
                    frame_url=payload.get("frame_url"),
                    is_main_frame=bool(payload.get("is_main_frame", True)),
                ),
                target=target,
                payload={
                    "client_seq": payload.get("client_seq"),
                    "client_ts": payload.get("client_ts"),
                    "extra": payload.get("extra", {}),
                },
                evidence_refs=evidence_refs,
            )
            self.event_bus.append(event)
        except Exception as e:
            log.warning("Failed to record client event: %s", e)

    def _on_framenavigated(self, frame: Any) -> None:
        """Record main-frame navigations on any page in the context.

        v0.5 only tracked the launch page's main frame, which broke for
        Salesforce-style flows where login → OTP → app each replace the
        active document. v0.9 tracks main-frame navigations on ANY page
        in the context (because the listener was attached when the page
        was created) and updates `_active_page` to the navigating page.

        Sub-frames are still ignored.
        """
        if self._stopping:
            return
        try:
            page = getattr(frame, "page", None)
            if page is None:
                return
            # Only record main-frame navigations.
            try:
                if frame is not page.main_frame:
                    return
            except Exception:
                return
            # The page that just navigated becomes the active page.
            self._active_page = page
            event = RawEvent(
                sequence=self.event_bus.next_sequence(),
                kind=RawEventKind.NAVIGATION,
                timestamp=now_utc(),
                url=frame.url,
                frame=FrameContext(frame_url=frame.url, is_main_frame=True),
                payload={},
                evidence_refs=[],
            )
            self.event_bus.append(event)
        except Exception as e:
            log.warning("Failed to record navigation: %s", e)

    def _on_request(self, request: Any) -> None:
        """Record a request being dispatched.

        Emits a NETWORK_REQUEST event for xhr/fetch/document only.
        """
        if self._stopping:
            return
        try:
            rtype = request.resource_type
            if rtype not in _NET_EVENT_KINDS:
                return

            request_body_ref: Optional[str] = None
            evidence_refs: list[EvidenceRef] = []
            if rtype in _NET_BODY_KINDS:
                try:
                    body = request.post_data
                    if isinstance(body, str) and body:
                        stored = self.evidence.put_bytes(
                            body.encode("utf-8"), kind="NETWORK_REQUEST"
                        )
                        request_body_ref = stored.blob_id
                        evidence_refs.append(
                            EvidenceRef(
                                blob_id=request_body_ref, kind="NETWORK_REQUEST"
                            )
                        )
                except Exception:
                    pass

            event = RawEvent(
                sequence=self.event_bus.next_sequence(),
                kind=RawEventKind.NETWORK_REQUEST,
                timestamp=now_utc(),
                url=request.url,
                frame=self._frame_context_for_request(request),
                network=NetworkInfo(
                    method=request.method,
                    url=request.url,
                    status=None,
                    resource_type=rtype,
                    request_body_ref=request_body_ref,
                ),
                payload={},
                evidence_refs=evidence_refs,
            )
            self.event_bus.append(event)
        except Exception as e:
            log.warning("Failed to record request: %s", e)

    def _on_response(self, response: Any) -> None:
        """Record a response received for a previously dispatched request.

        This handler is the most expensive one in the recorder because it
        calls `response.body()` synchronously to capture the payload as
        evidence. Salesforce Lightning emits a constant stream of XHR
        traffic, so on shutdown there can be dozens of these queued up.
        The `_stopping` short-circuit is what prevents shutdown from
        hanging for many seconds.
        """
        if self._stopping:
            return
        try:
            req = response.request
            rtype = req.resource_type
            if rtype not in _NET_EVENT_KINDS:
                return

            body_ref: Optional[str] = None
            evidence_refs: list[EvidenceRef] = []
            if rtype in _NET_BODY_KINDS:
                try:
                    body = response.body()
                    if body is not None and len(body) > 0:
                        stored = self.evidence.put_bytes(
                            body, kind="NETWORK_RESPONSE"
                        )
                        body_ref = stored.blob_id
                        evidence_refs.append(
                            EvidenceRef(blob_id=body_ref, kind="NETWORK_RESPONSE")
                        )
                except Exception:
                    pass

            event = RawEvent(
                sequence=self.event_bus.next_sequence(),
                kind=RawEventKind.NETWORK_RESPONSE,
                timestamp=now_utc(),
                url=req.url,
                frame=self._frame_context_for_request(req),
                network=NetworkInfo(
                    method=req.method,
                    url=req.url,
                    status=response.status,
                    resource_type=rtype,
                    response_body_ref=body_ref,
                ),
                payload={},
                evidence_refs=evidence_refs,
            )
            self.event_bus.append(event)
        except Exception as e:
            log.warning("Failed to record response: %s", e)

    def _on_request_failed(self, request: Any) -> None:
        """Record a request that failed before producing a response.

        Distinct from _on_request: this fires after a real failure
        (DNS error, abort, network error), not as part of the normal
        request lifecycle.
        """
        if self._stopping:
            return
        try:
            rtype = request.resource_type
            if rtype not in _NET_EVENT_KINDS:
                return
            event = RawEvent(
                sequence=self.event_bus.next_sequence(),
                kind=RawEventKind.NETWORK_REQUEST,
                timestamp=now_utc(),
                url=request.url,
                frame=self._frame_context_for_request(request),
                network=NetworkInfo(
                    method=request.method,
                    url=request.url,
                    status=None,
                    resource_type=rtype,
                ),
                payload={
                    "failure": str(request.failure) if request.failure else "unknown"
                },
                evidence_refs=[],
            )
            self.event_bus.append(event)
        except Exception as e:
            log.warning("Failed to record request failure: %s", e)

    # ---- helpers -------------------------------------------------------------

    def _frame_context_for_request(self, request: Any) -> FrameContext:
        """Resolve the FrameContext for a network event.

        Resolution rules:
          1. If `request.frame` is available, use its URL and compare it
             against the session's primary main_frame to determine
             is_main_frame.
          2. Otherwise, fall back to the session's primary page URL with
             is_main_frame=True.
          3. If even the fallback is unavailable, return an empty
             FrameContext.

        The request URL is intentionally NOT used as the frame URL.
        """
        try:
            frame = getattr(request, "frame", None)
        except Exception:
            frame = None

        if frame is not None:
            try:
                frame_url = frame.url
            except Exception:
                frame_url = None
            is_main = False
            # Compare against the request's own page main_frame first
            # (most accurate), then fall back to the active page.
            try:
                req_page = getattr(frame, "page", None)
                if req_page is not None:
                    is_main = frame is req_page.main_frame
                elif self._active_page is not None:
                    is_main = frame is self._active_page.main_frame
            except Exception:
                is_main = False
            return FrameContext(frame_url=frame_url, is_main_frame=is_main)

        page_for_fallback = self._active_page or (
            self._handles.page if self._handles else None
        )
        if page_for_fallback is not None:
            try:
                page_url = page_for_fallback.url
            except Exception:
                page_url = None
            return FrameContext(frame_url=page_url, is_main_frame=True)

        return FrameContext(frame_url=None, is_main_frame=False)

    def _safe_screenshot(self) -> Optional[str]:
        """Take a viewport screenshot of the active page and store it.

        Returns the blob id, or None on failure. Callers MUST check
        `self.capture_screenshots` before invoking this.
        """
        if self._handles is None:
            return None
        page = self._active_page or self._handles.page
        try:
            png = page.screenshot(full_page=False)
            stored = self.evidence.put_bytes(png, kind="SCREENSHOT")
            return stored.blob_id
        except Exception as e:
            log.debug("Screenshot failed: %s", e)
            return None
