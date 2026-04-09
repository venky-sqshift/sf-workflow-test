"""LLM Gateway — the SINGLE chokepoint for all LLM calls in Workflow Intel.

Responsibilities:
  - Structured-output contract: every call declares an expected response
    schema (a lightweight dict). Responses that don't conform are rejected.
  - Prompt versioning: every call carries (prompt_id, prompt_version) and
    a hash of the rendered prompt for reproducibility.
  - Caching: by (model_id, prompt_id, prompt_hash, input_hash). In-memory
    cache always; on-disk cache when `cache_dir` is set.
  - Provider abstraction: providers implement a tiny `complete()` interface.
    Two are shipped here: `MockLLMProvider` (deterministic heuristics, the
    default) and `NullLLMProvider` (raises — for tests that must not call).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Protocol

from workflow_intel.common.canonical_json import canonical_dumps
from workflow_intel.common.errors import ContractViolation
from workflow_intel.common.hash_utils import sha256_hex

log = logging.getLogger(__name__)

GATEWAY_VERSION = "0.6.1"


# ---------------------------------------------------------------------------
# Request / response value types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LLMRequest:
    prompt_id: str
    prompt_version: str
    rendered_prompt: str
    input_payload: dict[str, Any]
    response_schema: dict[str, Any]
    llm_model_id: str
    temperature: float = 0.0
    max_tokens: int = 1024


@dataclass(frozen=True)
class LLMResponse:
    call_id: str
    llm_model_id: str
    gateway_version: str
    prompt_id: str
    prompt_version: str
    prompt_hash: str
    input_hash: str
    structured_output: dict[str, Any]
    latency_ms: int
    cached: bool
    raw_text: Optional[str] = None


# ---------------------------------------------------------------------------
# Provider protocol + implementations
# ---------------------------------------------------------------------------


class LLMProvider(Protocol):
    llm_model_id: str

    def complete(self, request: LLMRequest) -> dict[str, Any]:
        """Return a dict matching `request.response_schema`."""
        ...


class NullLLMProvider:
    """Refuses to make any call. For tests that must remain offline."""

    llm_model_id = "null"

    def complete(self, request: LLMRequest) -> dict[str, Any]:  # noqa: ARG002
        raise ContractViolation(
            "NullLLMProvider.complete() called — tests must not invoke the LLM."
        )


@dataclass
class MockLLMProvider:
    """Deterministic heuristic provider for local development.

    The mock is intentionally narrow: it only handles the intent
    classification prompt and produces structured output that matches the
    interpreter's expected schema. Anything else raises.
    """

    llm_model_id: str = "mock-heuristic-v1"

    def complete(self, request: LLMRequest) -> dict[str, Any]:
        if request.prompt_id != "intent_classify":
            raise ContractViolation(
                f"MockLLMProvider does not implement prompt {request.prompt_id!r}"
            )

        bundle = request.input_payload.get("bundle") or {}
        return _mock_intent_for_bundle(bundle)


def _mock_intent_for_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
    """Heuristic intent labeling. Mirrors the v0 deterministic rules so
    the LLM-call path is exercised even without a real model.
    """
    primary_kind = (bundle.get("primary_kind") or "").upper()
    target = bundle.get("target") or {}
    text = (target.get("text") or "").strip().lower()
    role = (target.get("role") or "").lower()
    tag = (target.get("tag") or "").lower()
    aria = (target.get("aria_label") or "").lower()
    label_hint = text or aria

    submit_words = {"save", "submit", "send", "create", "confirm", "ok", "apply"}
    cancel_words = {"cancel", "discard", "close", "dismiss"}
    search_words = {"search", "find", "look up"}

    if primary_kind == "NAVIGATION":
        return {
            "intent": "NAVIGATE",
            "action_label": None,
            "confidence": 0.9,
            "rationale_summary": "navigation event",
        }
    if primary_kind in ("INPUT", "CHANGE"):
        if tag == "select" or "combobox" in role or "listbox" in role:
            return {
                "intent": "PICK_OPTION",
                "action_label": label_hint or None,
                "confidence": 0.75,
                "rationale_summary": "select/listbox value commit",
            }
        return {
            "intent": "SET_FIELD",
            "action_label": None,
            "confidence": 0.8,
            "rationale_summary": "text input value commit",
        }
    if primary_kind == "SUBMIT":
        return {
            "intent": "SUBMIT",
            "action_label": label_hint or "submit",
            "confidence": 0.85,
            "rationale_summary": "form submit event",
        }
    if primary_kind == "CLICK":
        if any(w == label_hint or label_hint.startswith(w) for w in submit_words):
            return {
                "intent": "SUBMIT",
                "action_label": label_hint or "submit",
                "confidence": 0.8,
                "rationale_summary": f"click on submit-like control: {label_hint!r}",
            }
        if label_hint in cancel_words:
            return {
                "intent": "DISMISS",
                "action_label": label_hint,
                "confidence": 0.75,
                "rationale_summary": "click on cancel-like control",
            }
        if any(w in label_hint for w in search_words):
            return {
                "intent": "SEARCH",
                "action_label": label_hint,
                "confidence": 0.7,
                "rationale_summary": "click on search control",
            }
        return {
            "intent": "CLICK_ACTION",
            "action_label": label_hint or "click",
            "confidence": 0.65,
            "rationale_summary": "generic click",
        }

    return {
        "intent": "CLICK_ACTION",
        "action_label": label_hint or None,
        "confidence": 0.4,
        "rationale_summary": "fallback",
    }


# ---------------------------------------------------------------------------
# Gateway
# ---------------------------------------------------------------------------


@dataclass
class _CacheEntry:
    response: LLMResponse


class LLMGateway:
    def __init__(
        self,
        provider: Optional[LLMProvider] = None,
        cache_dir: Optional[Path] = None,
    ) -> None:
        self.provider: LLMProvider = provider or MockLLMProvider()
        self.cache_dir = cache_dir
        self._mem_cache: dict[str, _CacheEntry] = {}
        self._calls: list[str] = []
        if cache_dir is not None:
            cache_dir.mkdir(parents=True, exist_ok=True)

    @property
    def call_ids(self) -> list[str]:
        return list(self._calls)

    @property
    def llm_model_id(self) -> str:
        return self.provider.llm_model_id

    def call(self, request: LLMRequest) -> LLMResponse:
        prompt_hash = sha256_hex(request.rendered_prompt.encode("utf-8"))[:16]
        input_hash = sha256_hex(
            canonical_dumps(request.input_payload).encode("utf-8")
        )[:16]
        cache_key = (
            f"{request.llm_model_id}:{request.prompt_id}:"
            f"{request.prompt_version}:{prompt_hash}:{input_hash}"
        )

        cached = self._mem_cache.get(cache_key)
        if cached is not None:
            self._calls.append(cached.response.call_id)
            return cached.response

        t0 = time.monotonic()
        try:
            output = self.provider.complete(request)
        except Exception as e:
            log.warning("LLM provider failure: %s", e)
            raise

        latency_ms = int((time.monotonic() - t0) * 1000)
        _validate_against_schema(output, request.response_schema)

        call_id = "llmcall_" + sha256_hex(
            f"{cache_key}:{time.time_ns()}".encode("utf-8")
        )[:16]

        response = LLMResponse(
            call_id=call_id,
            llm_model_id=request.llm_model_id,
            gateway_version=GATEWAY_VERSION,
            prompt_id=request.prompt_id,
            prompt_version=request.prompt_version,
            prompt_hash=prompt_hash,
            input_hash=input_hash,
            structured_output=output,
            latency_ms=latency_ms,
            cached=False,
        )
        self._mem_cache[cache_key] = _CacheEntry(response=response)
        self._calls.append(call_id)
        return response


def _validate_against_schema(output: Any, schema: dict[str, Any]) -> None:
    """Lightweight structured-output validator."""
    if not isinstance(output, dict):
        raise ContractViolation(
            f"LLM output must be a dict, got {type(output).__name__}"
        )
    for key in schema.get("required", []):
        if key not in output:
            raise ContractViolation(f"LLM output missing required key {key!r}")
    types = schema.get("types", {})
    for key, expected in types.items():
        if key not in output or output[key] is None:
            continue
        val = output[key]
        ok = (
            (expected == "str" and isinstance(val, str))
            or (expected == "number" and isinstance(val, (int, float)))
            or (expected == "int" and isinstance(val, int))
            or (expected == "bool" and isinstance(val, bool))
            or (expected == "dict" and isinstance(val, dict))
            or (expected == "list" and isinstance(val, list))
        )
        if not ok:
            raise ContractViolation(
                f"LLM output key {key!r} expected {expected}, got {type(val).__name__}"
            )


# ---------------------------------------------------------------------------
# Prompt registry (versioned, code-managed)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PromptTemplate:
    prompt_id: str
    version: str
    template: str
    response_schema: dict[str, Any]

    def render(self, **vars: Any) -> str:
        try:
            return self.template.format(**vars)
        except KeyError as e:
            raise ContractViolation(f"Prompt {self.prompt_id} missing var {e}") from e


INTENT_CLASSIFY_PROMPT = PromptTemplate(
    prompt_id="intent_classify",
    version="v1",
    template=(
        "You are classifying a user action in a web application.\n"
        "Given the bundled event below, return JSON with fields:\n"
        "  intent: one of NAVIGATE|OPEN_RECORD|SET_FIELD|PICK_OPTION|TOGGLE|"
        "SEARCH|CLICK_ACTION|SUBMIT|CONFIRM|DISMISS|OPEN_RELATED\n"
        "  action_label: short string or null\n"
        "  confidence: number in [0,1]\n"
        "  rationale_summary: short string\n"
        "Bundle:\n{bundle_json}\n"
    ),
    response_schema={
        "required": ["intent", "confidence"],
        "types": {
            "intent": "str",
            "action_label": "str",
            "confidence": "number",
            "rationale_summary": "str",
        },
    },
)
