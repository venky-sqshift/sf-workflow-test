"""`workflow-intel run-tests` — STUBBED."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

console = Console()


def register(app: typer.Typer) -> None:
    @app.command("run-tests")
    def run_tests(
        test: list[str] = typer.Option([], "--test"),  # noqa: ARG001, B008
        all_tests: bool = typer.Option(False, "--all"),  # noqa: ARG001
        project: Path = typer.Option(  # noqa: ARG001
            Path("./workflow-intel-project"), "--project"
        ),
        env_kind: str = typer.Option("sandbox", "--env-kind"),  # noqa: ARG001
        adapter: str = typer.Option("generic_web", "--adapter"),  # noqa: ARG001
        seed: str = typer.Option("seed-1", "--seed"),  # noqa: ARG001
        parallel: int = typer.Option(1, "--parallel"),  # noqa: ARG001
    ) -> None:
        """Execute one or more TestCases (non-production only)."""
        console.print(
            "[yellow]run-tests[/yellow] not yet implemented (deferred to Executor slice)."
        )
        raise typer.Exit(code=0)
