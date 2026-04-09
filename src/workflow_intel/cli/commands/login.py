"""`workflow-intel login` — open a browser, let the user authenticate, save state.

Saves Playwright `storage_state` (cookies + localStorage) to:
    <project>/auth/<name>.json

`record --auth <name>` then loads that state into a fresh browser
context, skipping the entire login flow on subsequent recordings.

This is the recommended way to record against Salesforce / any
authenticated app: log in once, then record many times against the
real app surface without re-authenticating each time.
"""

from __future__ import annotations

import os
import select
import signal
import sys
import time
from pathlib import Path

import typer
from rich.console import Console

from workflow_intel.recorder.browser import (
    launch_chromium,
    save_storage_state,
    shutdown,
)

console = Console()


def register(app: typer.Typer) -> None:
    @app.command("login")
    def login(
        url: str = typer.Option(..., "--url", help="URL of the login page"),
        name: str = typer.Option(
            ...,
            "--name",
            help="Friendly name for this auth state (e.g. 'sf-sandbox')",
        ),
        project: Path = typer.Option(
            Path("./workflow-intel-project"), "--project"
        ),
    ) -> None:
        """Open a browser, log in manually, and save the auth state."""
        project.mkdir(parents=True, exist_ok=True)
        auth_dir = project / "auth"
        auth_dir.mkdir(parents=True, exist_ok=True)
        auth_path = auth_dir / f"{name}.json"

        console.print(f"[cyan]Opening browser for login[/cyan]: {url}")
        console.print(
            f"[dim]Auth state will be saved to: {auth_path}[/dim]"
        )

        try:
            handles = launch_chromium(headed=True)
        except Exception as e:
            console.print(f"[red]Failed to launch browser[/red]: {e}")
            raise typer.Exit(code=4) from e

        try:
            handles.page.goto(url, wait_until="domcontentloaded")
        except Exception as e:
            console.print(f"[yellow]Initial navigation warning[/yellow]: {e}")

        console.print(
            "[bold cyan]Log in to the application in the browser window.[/bold cyan]"
        )
        console.print(
            "[bold cyan]When you reach the post-login landing page, "
            "wait ~5 seconds, then click into THIS terminal and press Ctrl-C "
            "to finish.[/bold cyan]"
        )
        console.print(
            "[dim]The auth state is snapshotted to disk every "
            f"{int(SNAPSHOT_INTERVAL_S)}s automatically, so the most recent "
            "snapshot is always preserved even if the browser tears down "
            "during shutdown.[/dim]"
        )
        console.print(
            "[dim]A second Ctrl-C will hard-exit if anything is stuck.[/dim]"
        )

        # Wait for the user to indicate login is complete. The wait
        # loop snapshots the storage state to disk every 5 seconds so
        # we always have a recent copy, even if Ctrl-C tears down the
        # browser context before we can do an explicit final save.
        snapshot_count = _wait_for_login_done(handles, auth_path)

        # Best-effort final save. If it succeeds we have a fully
        # up-to-date snapshot. If it fails (because Playwright's Node
        # subprocess received the same SIGINT we did and tore down the
        # context), the periodic snapshot from a few seconds ago is
        # still on disk and remains usable.
        final_saved = False
        try:
            save_storage_state(handles, auth_path)
            final_saved = True
        except Exception as e:
            if snapshot_count == 0:
                console.print(f"[red]Failed to save auth state[/red]: {e}")
                _force_shutdown(handles)
                raise typer.Exit(code=4) from e
            console.print(
                "[yellow]Final save failed (browser closed during shutdown), "
                f"but {snapshot_count} periodic snapshot(s) were persisted.[/yellow]"
            )

        console.print()
        console.print(f"[bold green]Auth state saved[/bold green]: {auth_path}")
        if not final_saved:
            console.print(
                "[dim]Note: most recent snapshot is from up to ~5s before exit.[/dim]"
            )
        console.print(
            f"[dim]Use it with:[/dim] workflow-intel record --auth {name} ..."
        )

        _force_shutdown(handles)
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)


_sigint_received = False


def _on_sigint(signum, frame):  # noqa: ARG001
    """First Ctrl-C: set the flag AND restore the default handler.

    A second Ctrl-C will then trigger Python's default SIGINT behavior
    (raise KeyboardInterrupt → process terminates), which is the user's
    escape hatch if our cooperative shutdown is somehow stuck.
    """
    global _sigint_received
    _sigint_received = True
    signal.signal(signal.SIGINT, signal.SIG_DFL)


SNAPSHOT_INTERVAL_S: float = 5.0
HEALTH_CHECK_INTERVAL_S: float = 5.0


def _wait_for_login_done(handles, auth_path: Path) -> int:
    """Wait until the user signals login is complete.

    Returns the number of successful periodic snapshots taken during
    the wait. The caller can use this to decide whether a failed final
    save is fatal or just a "best-effort retry that didn't help."

    Why we snapshot periodically:

      Pressing Ctrl-C in the terminal sends SIGINT to the entire
      foreground process group, which includes Playwright's Node.js
      driver subprocess. Node has its own SIGINT handler that closes
      all browsers and contexts. By the time our Python code wakes up
      and calls `context.storage_state()`, the context is gone.

      So we proactively snapshot every SNAPSHOT_INTERVAL_S seconds.
      Most of these calls are silent — we don't print on each save —
      but the most recent successful snapshot is always on disk by
      the time SIGINT arrives.

    Why we use plain time.sleep instead of page.wait_for_timeout:

      The login command doesn't bind `__wfi_emit` so there are no JS
      callbacks to deliver. We don't need Playwright pumped at all —
      the browser is a separate OS process. Plain time.sleep is
      interruptible by signals on POSIX, which lets Ctrl-C land
      cleanly without waiting for Playwright's transport to drain.
    """
    global _sigint_received
    _sigint_received = False
    old_handler = signal.signal(signal.SIGINT, _on_sigint)
    stdin_is_tty = sys.stdin is not None and sys.stdin.isatty()
    last_health_check = time.monotonic()
    last_snapshot = 0.0  # 0 → first iteration triggers a snapshot attempt
    snapshot_count = 0
    try:
        while True:
            if _sigint_received:
                return snapshot_count
            try:
                time.sleep(0.05)
            except KeyboardInterrupt:
                return snapshot_count
            if _sigint_received:
                return snapshot_count

            now = time.monotonic()

            # Periodic snapshot. Silent — we don't want to spam the
            # console while the user is typing in the browser.
            if now - last_snapshot >= SNAPSHOT_INTERVAL_S:
                last_snapshot = now
                try:
                    handles.context.storage_state(path=str(auth_path))
                    snapshot_count += 1
                except Exception:
                    pass  # context not yet ready, or already torn down

            # Periodic browser health check. If the user closed the
            # window manually, exit cleanly.
            if now - last_health_check > HEALTH_CHECK_INTERVAL_S:
                last_health_check = now
                try:
                    _ = handles.page.url
                except Exception:
                    return snapshot_count

            if stdin_is_tty:
                try:
                    ready, _, _ = select.select([sys.stdin], [], [], 0)
                except (OSError, ValueError, InterruptedError):
                    ready = []
                except KeyboardInterrupt:
                    return snapshot_count
                if ready:
                    try:
                        sys.stdin.readline()
                    except (KeyboardInterrupt, EOFError):
                        pass
                    return snapshot_count
    finally:
        try:
            signal.signal(signal.SIGINT, old_handler)
        except Exception:
            pass


def _force_shutdown(handles, timeout_s: int = 3) -> None:
    """Best-effort browser teardown with a SIGALRM watchdog."""
    if not hasattr(signal, "SIGALRM"):
        try:
            shutdown(handles)
        except Exception:
            pass
        return

    class _T(Exception):
        pass

    def _alarm(signum, frame):  # noqa: ARG001
        raise _T()

    old = signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(timeout_s)
    try:
        shutdown(handles)
    except _T:
        pass
    except Exception:
        pass
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def _import_time(_t=time):  # type: ignore[no-untyped-def]
    """Keep `time` imported for the watchdog timestamps; satisfy linters."""
    return _t.monotonic()
