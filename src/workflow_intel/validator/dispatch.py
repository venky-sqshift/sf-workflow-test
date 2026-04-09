"""Closed-vocabulary assertion dispatch.

The vocabulary is FIXED. Adding a new AssertionKind requires a schema bump,
a new evaluator class, and registration in this dispatch table.

There is no runtime registration. The table is closed at import time.
"""

from __future__ import annotations

from typing import Any

from workflow_intel.common.errors import ContractViolation
from workflow_intel.validator.base import AssertionEvaluator, EvaluationContext

# TODO(v0.7+): populate from workflow_intel.validator.evaluators.* once those land.
_DISPATCH: dict[str, AssertionEvaluator] = {}


def register(kind: str, evaluator: AssertionEvaluator) -> None:
    if kind in _DISPATCH:
        raise ContractViolation(f"Duplicate evaluator registration for {kind!r}")
    _DISPATCH[kind] = evaluator


def evaluate(assertion: Any, context: EvaluationContext) -> Any:
    kind = getattr(assertion, "kind", None)
    if kind is None:
        raise ContractViolation("Assertion missing 'kind' field")
    kind_value = getattr(kind, "value", kind)
    evaluator = _DISPATCH.get(kind_value)
    if evaluator is None:
        raise ContractViolation(
            f"No evaluator registered for assertion kind {kind_value!r}"
        )
    return evaluator.evaluate(assertion, context)
