"""`workflow-intel inbox` — list ambiguity items.

Read-only in v0.7b. Filtering by status and kind only. Resolution flows
(human-in-the-loop) land in a future slice.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from workflow_intel.discovery.ambiguity_store import AmbiguityStore
from workflow_intel.schemas.ambiguity import AmbiguityKind, AmbiguityStatus

console = Console()


def register(app: typer.Typer) -> None:
    @app.command("inbox")
    def inbox(
        project: Path = typer.Option(
            Path("./workflow-intel-project"), "--project"
        ),
        status: Optional[str] = typer.Option(
            None,
            "--status",
            help="Filter: OPEN | RESOLVED | IGNORED",
        ),
        kind: Optional[str] = typer.Option(
            None,
            "--kind",
            help=(
                "Filter: ENTITY_NAME_CONFLICT | FIELD_NAME_CONFLICT | "
                "LOW_CONFIDENCE_ENTITY | LOW_CONFIDENCE_FIELD | "
                "MULTIPLE_CANDIDATE_BINDINGS"
            ),
        ),
    ) -> None:
        """List ambiguity items in the project."""
        if not project.exists():
            console.print(f"[red]Project not found:[/red] {project}")
            raise typer.Exit(code=2)

        status_filter: Optional[AmbiguityStatus] = None
        if status is not None:
            try:
                status_filter = AmbiguityStatus(status.upper())
            except ValueError:
                console.print(f"[red]Unknown status:[/red] {status!r}")
                raise typer.Exit(code=2) from None

        kind_filter: Optional[AmbiguityKind] = None
        if kind is not None:
            try:
                kind_filter = AmbiguityKind(kind.upper())
            except ValueError:
                console.print(f"[red]Unknown kind:[/red] {kind!r}")
                raise typer.Exit(code=2) from None

        store = AmbiguityStore(project)
        items = store.list_all(
            status_filter=status_filter, kind_filter=kind_filter
        )

        if not items:
            console.print("[dim]Inbox is empty.[/dim]")
            raise typer.Exit(code=0)

        table = Table(title=f"Ambiguity inbox ({len(items)} items)")
        table.add_column("id", style="cyan", no_wrap=True)
        table.add_column("kind")
        table.add_column("severity")
        table.add_column("status")
        table.add_column("summary", overflow="fold")

        for item in items:
            table.add_row(
                item.ambiguity_id[:10] + "…",
                item.kind.value,
                item.severity.value,
                item.status.value,
                item.summary,
            )
        console.print(table)
        raise typer.Exit(code=0)
