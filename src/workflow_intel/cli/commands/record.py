"""`workflow-intel record` — launch instrumented browser and capture a raw trace.

Behavior notes:
  - Network capture: requests, responses, and request failures are all
    recorded for xhr/fetch/document. Response bodies are captured as
    evidence for xhr/fetch (best effort).
  - Input throttling: in-page `input` events are throttled per-element to
    200ms. `change` events are not throttled.
  - Screenshots: taken on CLICK and SUBMIT by default. Disable with
    --no-screenshots.
  - Popups: minimal — when a new page opens, its events flow into the
    same RawTrace. Multi-page workflows are not yet first-class.

Stop signal:
  Playwright's sync API runs on a single thread. A naive `input()` call
  would block the main thread and prevent JS-side events from being
  delivered to Python while we wait. Instead, we run a pump-and-poll
  loop: periodically `session.pump()` so Playwright delivers events,
  and check stdin non-blockingly via `select` so an Enter or Ctrl-C
  cleanly terminates without missing in-flight events.
"""

from __future__ import annotations

import os
import select
import signal
import sys
import time
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from workflow_intel.adapters.registry import get_adapter
from workflow_intel.evidence.store import EvidenceStore
from workflow_intel.recorder.session import RecordingSession
from workflow_intel.recorder.trace_writer import write_trace

console = Console()


# Module-level flag set by the SIGINT handler. The handler can't easily
# share state with `_wait_for_stop_signal` via a closure because Python
# signal handlers must be installed at module level for clean reset.
_sigint_received = False


def _on_sigint(signum, frame):  # noqa: ARG001
    """SIGINT (Ctrl-C) handler — set a flag instead of raising.

    Setting a flag is much friendlier than raising KeyboardInterrupt
    because the wait loop can finish its current pump() call cleanly
    and exit on the next iteration. No exception unwinding mid-syscall,
    no half-delivered Playwright events.
    """
    global _sigint_received
    _sigint_received = True


def _wait_for_stop_signal(
    session: RecordingSession,
    *,
    pump_interval_ms: int = 100,
    max_duration_s: float | None = None,
) -> str:
    """Pump Playwright while waiting for a stop signal.

    Stop signals (in priority order):
      1. Ctrl-C (SIGINT)         — primary, always works
      2. --duration deadline     — autonomous, works without focus
      3. Browser closed manually — by closing the Chromium window
      4. Enter on stdin          — works only when terminal has focus
                                    AND stdin.isatty() is True

    Returns the reason: "interrupt", "timeout", "browser_closed", or "enter".
    """
    global _sigint_received
    _sigint_received = False

    start = time.monotonic()
    stdin_is_tty = sys.stdin is not None and sys.stdin.isatty()

    # Install our SIGINT handler. We restore it on exit so the rest of
    # the CLI behaves normally.
    old_handler = signal.signal(signal.SIGINT, _on_sigint)
    try:
        while True:
            if _sigint_received:
                return "interrupt"

            # Stop if the session was already stopped or browser disappeared.
            if session._stopping or session._handles is None:  # noqa: SLF001
                return "browser_closed"

            # Honour optional --duration cap.
            if (
                max_duration_s is not None
                and (time.monotonic() - start) >= max_duration_s
            ):
                return "timeout"

            # Pump Playwright so JS-side events are delivered. Any
            # exception (including KeyboardInterrupt that escapes our
            # handler) is caught and treated as a stop signal.
            try:
                session.pump(pump_interval_ms)
            except KeyboardInterrupt:
                return "interrupt"
            except Exception:
                return "browser_closed"

            if _sigint_received:
                return "interrupt"

            # Non-blocking stdin check. Disabled when stdin is not a tty
            # (piped input, IDE-integrated terminals where isatty()
            # returns False, etc.) — those cases must rely on Ctrl-C
            # or --duration.
            if stdin_is_tty:
                try:
                    ready, _, _ = select.select([sys.stdin], [], [], 0)
                except (OSError, ValueError, InterruptedError):
                    ready = []
                except KeyboardInterrupt:
                    return "interrupt"
                if ready:
                    try:
                        sys.stdin.readline()
                    except (KeyboardInterrupt, EOFError):
                        return "interrupt"
                    return "enter"
    finally:
        signal.signal(signal.SIGINT, old_handler)


def register(app: typer.Typer) -> None:
    @app.command("record")
    def record(
        url: str = typer.Option(..., "--url", help="Starting URL of the workflow"),
        name: str = typer.Option("recording", "--name", help="Human-readable name"),
        adapter: str = typer.Option("generic_web", "--adapter"),
        project: Path = typer.Option(Path("./workflow-intel-project"), "--project"),
        headed: bool = typer.Option(True, "--headed/--headless"),
        screenshots: bool = typer.Option(
            True,
            "--screenshots/--no-screenshots",
            help="Capture viewport screenshots on CLICK and SUBMIT events.",
        ),
        duration: float = typer.Option(
            0.0,
            "--duration",
            help="Optional max recording duration in seconds (0 = unlimited).",
        ),
        auth: Optional[str] = typer.Option(
            None,
            "--auth",
            help=(
                "Name of a saved auth state under <project>/auth/<name>.json. "
                "Create one with `workflow-intel login`. Skips the login flow."
            ),
        ),
        pierce_shadow_dom: Optional[bool] = typer.Option(
            None,
            "--pierce-shadow-dom/--no-pierce-shadow-dom",
            help=(
                "Walk open shadow roots and attach event listeners inside "
                "them. Required for Lightning, LWC, Stencil, etc. "
                "Defaults to the adapter's preference (auto-enabled for "
                "salesforce_lightning)."
            ),
        ),
    ) -> None:
        """Launch an instrumented browser and record a workflow."""
        project.mkdir(parents=True, exist_ok=True)
        evidence = EvidenceStore(project)

        # Resolve adapter and let it influence default piercing behavior.
        adapter_obj = get_adapter(adapter)
        effective_pierce = (
            pierce_shadow_dom
            if pierce_shadow_dom is not None
            else adapter_obj.wants_shadow_dom_piercing()
        )

        # Resolve auth file if --auth was given.
        storage_state_path: Optional[Path] = None
        if auth is not None:
            storage_state_path = project / "auth" / f"{auth}.json"
            if not storage_state_path.exists():
                console.print(
                    f"[red]Auth state not found:[/red] {storage_state_path}"
                )
                console.print(
                    f"[dim]Run:[/dim] workflow-intel login --url <login-url> "
                    f"--name {auth} --project {project}"
                )
                raise typer.Exit(code=2)

        session = RecordingSession(
            url=url,
            name=name,
            adapter_name=adapter,
            evidence_store=evidence,
            headed=headed,
            capture_screenshots=screenshots,
            pierce_shadow_dom=effective_pierce,
            storage_state_path=storage_state_path,
        )

        console.print(f"[cyan]Starting recording[/cyan]: {name!r} -> {url}")
        console.print(
            f"[dim]Adapter: {adapter}  "
            f"pierce_shadow_dom: {effective_pierce}  "
            f"auth: {'yes (' + auth + ')' if auth else 'no'}[/dim]"
        )
        if not screenshots:
            console.print("[dim]Screenshots disabled.[/dim]")
        try:
            session.start()
        except Exception as e:
            console.print(f"[red]Failed to start recording[/red]: {e}")
            raise typer.Exit(code=4) from e

        console.print(f"[green]Recording active[/green] (id={session.recording_id})")
        console.print(
            "[bold cyan]To stop:[/bold cyan] press [bold]Ctrl-C in this terminal[/bold] "
            "(Enter also works if the terminal has focus)."
        )
        if duration > 0:
            console.print(f"[dim]Auto-stop after {duration:.0f}s.[/dim]")
        # Diagnostic so we can see immediately why Enter might not work.
        if not (sys.stdin is not None and sys.stdin.isatty()):
            console.print(
                "[yellow]Note: stdin is not a TTY in this environment; "
                "Enter detection is disabled. Use Ctrl-C or --duration.[/yellow]"
            )

        try:
            reason = _wait_for_stop_signal(
                session,
                max_duration_s=duration if duration > 0 else None,
            )
            if reason == "interrupt":
                console.print("[yellow]Interrupted, stopping...[/yellow]")
            elif reason == "timeout":
                console.print("[yellow]Duration reached, stopping...[/yellow]")
            elif reason == "browser_closed":
                console.print(
                    "[yellow]Browser closed externally, stopping...[/yellow]"
                )
        except KeyboardInterrupt:
            # Defensive: a Ctrl-C during the wait loop also lands here.
            console.print("[yellow]Interrupted, stopping...[/yellow]")

        # Phase 1: mark the session stopped so handlers stop doing I/O.
        session.stop()

        # Phase 2: build and persist the trace BEFORE touching the
        # browser. If the browser teardown then hangs (which it can on
        # Salesforce due to long-polling XHRs), the trace artifact is
        # already on disk and Discovery / build-graph can use it.
        trace = session.finalize()
        path = write_trace(trace, project)

        console.print()
        console.print("[bold green]Recording complete[/bold green]")
        console.print(f"  recording_id : {trace.recording_id}")
        console.print(f"  trace_id     : {trace.id}")
        console.print(f"  events       : {len(trace.events)}")
        console.print(f"  evidence     : {len(trace.evidence_manifest)} blobs")
        console.print(f"  written to   : {path}")

        # Phase 3: best-effort browser teardown with a hard watchdog.
        # `session.close()` calls `browser.close()` which is fast in the
        # common case but can still hang on Salesforce-style pages
        # whose Playwright transport is mid-flight. The SIGALRM
        # watchdog gives it 3 seconds; after that we abandon cleanup
        # and force-exit. The trace is already on disk, so this is safe.
        _close_with_watchdog(session, timeout_s=3)

        # `os._exit(0)` instead of `typer.Exit` so any lingering
        # Playwright greenlets / threads can't keep the process alive.
        # All artifacts (trace, evidence) were flushed in Phase 2.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)


def _close_with_watchdog(session: RecordingSession, *, timeout_s: int) -> None:
    """Run session.close() under a SIGALRM watchdog (POSIX only).

    On Windows or any platform without SIGALRM, falls back to a plain
    close() with no timeout.
    """
    if not hasattr(signal, "SIGALRM"):
        try:
            session.close()
        except Exception as e:
            console.print(
                f"[yellow]Browser cleanup error (trace already saved): {e}[/yellow]"
            )
        return

    class _CloseTimeout(Exception):
        pass

    def _alarm(signum, frame):  # noqa: ARG001
        raise _CloseTimeout()

    old_handler = signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(timeout_s)
    try:
        session.close()
    except _CloseTimeout:
        console.print(
            "[yellow]Browser cleanup timed out after "
            f"{timeout_s}s (trace already saved).[/yellow]"
        )
    except KeyboardInterrupt:
        console.print(
            "[yellow]Browser cleanup interrupted (trace already saved).[/yellow]"
        )
    except Exception as e:
        console.print(
            f"[yellow]Browser cleanup error (trace already saved): {e}[/yellow]"
        )
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old_handler)
