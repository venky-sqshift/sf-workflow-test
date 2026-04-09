"""Validator base interface and dispatch contract.

╔══════════════════════════════════════════════════════════════════════════╗
║  HARD INVARIANT — NO LLM IN THE VERDICT PATH                              ║
║                                                                            ║
║  This package MUST NOT import:                                            ║
║    - workflow_intel.interpreter.*                                         ║
║    - workflow_intel.interpreter.llm_gateway                               ║
║    - anthropic, openai, or any LLM SDK                                    ║
║    - workflow_intel.discovery.* (which transitively touches the gateway) ║
║                                                                            ║
║  Verdicts are computed by deterministic, pure functions over typed        ║
║  evidence. An LLM may post-hoc *describe* a failure (in the reporter,    ║
║  not here), but never *decide* one.                                      ║
║                                                                            ║
║  This rule is enforced by:                                                ║
║    - tests/validator/test_no_llm_dependency.py                            ║
║    - scripts/check_import_boundaries.py                                   ║
╚══════════════════════════════════════════════════════════════════════════╝
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional, Protocol


@dataclass(frozen=True)
class EvaluationContext:
    """All inputs an evaluator may legally consume.

    No raw page handles. No live network. No LLM client. Only typed,
    pre-captured evidence.
    """

    snapshot_before: Optional[Any]
    snapshot_after: Optional[Any]
    network_window: Optional[Any]
    adapter_query_results: dict[str, Any]
    domain_model_version: str


class AssertionEvaluator(Protocol):
    """Pure function from (assertion, context) to a verdict.

    Implementations must be deterministic and side-effect-free.
    """

    kind: str

    def evaluate(self, assertion: Any, context: EvaluationContext) -> Any: ...


class BaseEvaluator(ABC):
    """Convenience base. Evaluators may inherit or just implement the protocol."""

    kind: str

    @abstractmethod
    def evaluate(self, assertion: Any, context: EvaluationContext) -> Any: ...
