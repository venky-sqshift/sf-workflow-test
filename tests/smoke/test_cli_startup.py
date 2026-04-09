"""Smoke test: the CLI imports and `workflow-intel version` runs."""

from __future__ import annotations

from typer.testing import CliRunner

from workflow_intel.cli.main import app


def test_cli_help_runs() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "workflow-intel" in result.stdout.lower()


def test_cli_version_runs() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "workflow-intel" in result.stdout.lower()
