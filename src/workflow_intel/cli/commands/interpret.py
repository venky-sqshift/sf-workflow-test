"""`workflow-intel interpret` — lift a RawTrace into SemanticActions."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from workflow_intel.evidence.store import EvidenceStore
from workflow_intel.interpreter.llm_gateway import LLMGateway, MockLLMProvider
from workflow_intel.interpreter.pipeline import InterpreterPipeline
from workflow_intel.registry.schema_registry import SchemaRegistry

console = Console()


def register(app: typer.Typer) -> None:
    @app.command("interpret")
    def interpret(
        trace: str = typer.Option(
            ...,
            "--trace",
            help="RawTrace id (rt_<hash>) or path to a raw trace JSON file.",
        ),
        project: Path = typer.Option(Path("./workflow-intel-project"), "--project"),
        model: Optional[str] = typer.Option(
            None,
            "--model",
            help="LLM model id. Defaults to the mock heuristic provider.",
        ),
        prompt_version: Optional[str] = typer.Option(  # noqa: ARG001
            None,
            "--prompt-version",
            help="Prompt registry version pin (informational in v0.6).",
        ),
    ) -> None:
        """Interpret a previously-recorded RawTrace into SemanticActions."""
        project.mkdir(parents=True, exist_ok=True)

        trace_path = _resolve_trace_path(trace, project)
        if not trace_path.exists():
            console.print(f"[red]Trace not found:[/red] {trace_path}")
            raise typer.Exit(code=2)

        try:
            raw_trace = SchemaRegistry.load_path("RawTrace", trace_path)
        except Exception as e:
            console.print(f"[red]Failed to load trace[/red]: {e}")
            raise typer.Exit(code=3) from e

        evidence = EvidenceStore(project)
        provider = MockLLMProvider(llm_model_id=model) if model else MockLLMProvider()
        gateway = LLMGateway(provider=provider)

        pipeline = InterpreterPipeline(evidence_store=evidence, gateway=gateway)

        console.print(
            f"[cyan]Interpreting[/cyan] {raw_trace.id} "
            f"({len(raw_trace.events)} raw events)"
        )
        try:
            result = pipeline.run(raw_trace, project_dir=project)
        except Exception as e:
            console.print(f"[red]Interpretation failed[/red]: {e}")
            raise typer.Exit(code=4) from e

        console.print()
        console.print("[bold green]Interpretation complete[/bold green]")
        console.print(f"  interpretation_id : {result.manifest.interpretation_id}")
        console.print(f"  raw_trace_id      : {result.manifest.raw_trace_id}")
        console.print(f"  semantic_actions  : {len(result.actions)}")
        console.print(
            f"  flagged           : {result.manifest.flagged_for_review_count}"
        )
        console.print(f"  warnings          : {len(result.manifest.warnings)}")
        console.print(f"  manifest          : {result.manifest_path}")
        if result.action_paths:
            console.print(
                f"  actions written to: {result.action_paths[0].parent}/"
            )
        if result.manifest.warnings:
            console.print()
            console.print("[yellow]Warnings:[/yellow]")
            for w in result.manifest.warnings[:10]:
                console.print(f"  - {w}")
            if len(result.manifest.warnings) > 10:
                console.print(f"  ... and {len(result.manifest.warnings) - 10} more")
        raise typer.Exit(code=0)


def _resolve_trace_path(trace: str, project: Path) -> Path:
    if trace.endswith(".json") or "/" in trace or "\\" in trace:
        return Path(trace)
    return project / "raw_traces" / f"{trace}.json"
