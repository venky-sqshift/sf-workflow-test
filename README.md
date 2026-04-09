# Workflow Intel

Semantic workflow recording and validation for enterprise web applications.

Workflow Intel observes a human performing a business process in a web app,
lifts the raw browser events into typed semantic actions, discovers the
underlying domain model, and generates deterministic test cases that validate
the workflow.

This is **not** a UI testing tool. It is a system that captures, understands,
and validates business workflows.

## Status

v0.6.1 — recorder + interpreter slices on disk. Architecture (v0.1, v0.2),
contracts (v0.3), scaffold (v0.4), recorder (v0.5), and interpreter (v0.6) are
all materialized. Discovery, graph, generator, executor, and validator
expansion are intentionally deferred.

## Install

```
pip install -e ".[dev]"
playwright install chromium
```

## Quickstart

```
workflow-intel record --url https://my-sandbox.salesforce.com --name create-opportunity
workflow-intel interpret --trace rt_<hash>
```

## CLI commands

| Command | Status |
|---|---|
| `workflow-intel record` | Implemented (v0.5) |
| `workflow-intel interpret` | Implemented (v0.6) |
| `workflow-intel discover` | Stubbed |
| `workflow-intel build-graph` | Stubbed |
| `workflow-intel generate-tests` | Stubbed |
| `workflow-intel run-tests` | Stubbed |
| `workflow-intel report` | Stubbed |
| `workflow-intel inbox` | Stubbed |
| `workflow-intel validate-artifact` | Stubbed |
| `workflow-intel migrate-artifact` | Stubbed |

Global options on every command:

- `--project PATH` (default: `./workflow-intel-project`)
- `--log-level [debug|info|warn|error]`
- `--no-color`
- `--json`

## Hard rules

- The `validator/` package is structurally barred from importing the LLM
  gateway. Verdicts are deterministic.
- All persisted artifacts go through `workflow_intel.registry.schema_registry`.
- All artifact IDs are content-addressed.
- Replay refuses to run against production environments.

## Development

```
make install
make test
make lint
make boundaries
```
