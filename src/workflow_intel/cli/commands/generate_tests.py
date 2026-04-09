"""`workflow-intel generate-tests` — STUBBED."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

console = Console()


def register(app: typer.Typer) -> None:
    @app.command("generate-tests")
    def generate_tests(
        graph: str = typer.Option(..., "--graph"),  # noqa: ARG001
        project: Path = typer.Option(  # noqa: ARG001
            Path("./workflow-intel-project"), "--project"
        ),
        kinds: str = typer.Option(  # noqa: ARG001
            "happy,negative,boundary", "--kinds"
        ),
        max_cases: int = typer.Option(50, "--max-cases"),  # noqa: ARG001
    ) -> None:
        """Generate TestCases from a workflow + DomainModel."""
        console.print(
            "[yellow]generate-tests[/yellow] not yet implemented "
            "(deferred to Generator slice)."
        )
        raise typer.Exit(code=0)
