"""Workflow Intel CLI entrypoint.

All commands are subcommands of the single `workflow-intel` Typer app.
Each command module exposes a `register(app)` function that attaches
its command(s).
"""

from __future__ import annotations

import logging

import typer
from rich.console import Console

from workflow_intel._version import __version__
from workflow_intel.cli.commands import (
    build_graph,
    discover,
    generate_tests,
    inbox,
    interpret,
    login,
    migrate_artifact,
    rebind,
    record,
    report,
    run_tests,
    validate_artifact,
)

app = typer.Typer(
    name="workflow-intel",
    help="Semantic workflow recording and validation.",
    no_args_is_help=True,
    add_completion=False,
)

console = Console()


@app.callback()
def _root(
    ctx: typer.Context,
    log_level: str = typer.Option("info", "--log-level", help="debug|info|warn|error"),
    no_color: bool = typer.Option(False, "--no-color", help="Disable colored output"),
    json_output: bool = typer.Option(
        False, "--json", help="Emit machine-readable output"
    ),
) -> None:
    logging.basicConfig(
        level=getattr(logging, log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    ctx.ensure_object(dict)
    ctx.obj["json"] = json_output
    ctx.obj["no_color"] = no_color


@app.command("version")
def version() -> None:
    """Print the Workflow Intel version."""
    console.print(f"workflow-intel {__version__}")


# Register all subcommands.
record.register(app)
interpret.register(app)
discover.register(app)
build_graph.register(app)
generate_tests.register(app)
run_tests.register(app)
report.register(app)
inbox.register(app)
rebind.register(app)
login.register(app)
validate_artifact.register(app)
migrate_artifact.register(app)


if __name__ == "__main__":
    app()
