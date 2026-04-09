"""Intent classification for bundled actions.

Strategy:
  1. Try deterministic heuristics first. If a heuristic produces a result
     with confidence >= HEURISTIC_AUTOACCEPT, return it without calling
     the LLM.
  2. Otherwise, call the LLM Gateway with the structured-output prompt
     and return the result.

LLM rationale text is NEVER persisted as truth — only the typed
classification fields are surfaced to the SemanticAction builder.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from workflow_intel.interpreter.bundling import Bundle
from workflow_intel.interpreter.llm_gateway import (
    INTENT_CLASSIFY_PROMPT,
    LLMGateway,
    LLMRequest,
)
from workflow_intel.schemas.raw_trace import ElementInfo, RawEvent, RawEventKind
from workflow_intel.schemas.semantic_action import Intent

HEURISTIC_AUTOACCEPT: float = 0.80

_SUBMIT_WORDS = {"save", "submit", "send", "create", "confirm", "ok", "apply", "next"}
_CANCEL_WORDS = {"cancel", "discard", "close", "dismiss", "back"}
_SEARCH_WORDS = {"search", "find", "look up"}


@dataclass
class ClassifiedAction:
    intent: Intent
    action_label: Optional[str]
    confidence: float
    rationale: str
    used_llm: bool
    llm_call_id: Optional[str] = None
    field_label_hint: Optional[str] = None
    value_hint: Optional[str] = None
    flagged_for_review: bool = False
    review_reasons: list[str] = field(default_factory=list)


def classify_bundle(bundle: Bundle, gateway: LLMGateway) -> ClassifiedAction:
    heuristic = _heuristic(bundle)
    if heuristic is not None and heuristic.confidence >= HEURISTIC_AUTOACCEPT:
        return heuristic

    return _classify_via_gateway(bundle, gateway, fallback=heuristic)


def _heuristic(bundle: Bundle) -> Optional[ClassifiedAction]:
    primary: RawEvent = bundle.primary
    target: Optional[ElementInfo] = primary.target
    label_hint = _label_hint(target)
    value_hint = _value_hint(target)
    field_hint = _field_label_hint(target)

    if primary.kind == RawEventKind.NAVIGATION:
        return ClassifiedAction(
            intent=Intent.NAVIGATE,
            action_label=None,
            confidence=0.95,
            rationale="navigation event",
            used_llm=False,
        )

    if primary.kind in (RawEventKind.INPUT, RawEventKind.CHANGE):
        if target is not None and _looks_like_picker(target):
            return ClassifiedAction(
                intent=Intent.PICK_OPTION,
                action_label=None,
                confidence=0.85,
                rationale="select/listbox value commit",
                used_llm=False,
                field_label_hint=field_hint,
                value_hint=value_hint,
            )
        return ClassifiedAction(
            intent=Intent.SET_FIELD,
            action_label=None,
            confidence=0.85,
            rationale="text input value commit",
            used_llm=False,
            field_label_hint=field_hint,
            value_hint=value_hint,
        )

    if primary.kind == RawEventKind.SUBMIT:
        return ClassifiedAction(
            intent=Intent.SUBMIT,
            action_label=label_hint or "submit",
            confidence=0.90,
            rationale="form submit event",
            used_llm=False,
        )

    if primary.kind == RawEventKind.CLICK:
        normalized = (label_hint or "").strip().lower()
        if normalized:
            if normalized in _SUBMIT_WORDS or any(
                normalized.startswith(w + " ") or normalized == w
                for w in _SUBMIT_WORDS
            ):
                return ClassifiedAction(
                    intent=Intent.SUBMIT,
                    action_label=label_hint,
                    confidence=0.85,
                    rationale=f"click on submit-like control: {normalized!r}",
                    used_llm=False,
                )
            if normalized in _CANCEL_WORDS:
                return ClassifiedAction(
                    intent=Intent.DISMISS,
                    action_label=label_hint,
                    confidence=0.82,
                    rationale="click on cancel-like control",
                    used_llm=False,
                )
            if any(w in normalized for w in _SEARCH_WORDS):
                return ClassifiedAction(
                    intent=Intent.SEARCH,
                    action_label=label_hint,
                    confidence=0.78,
                    rationale="click on search control",
                    used_llm=False,
                )
        return ClassifiedAction(
            intent=Intent.CLICK_ACTION,
            action_label=label_hint,
            confidence=0.55,
            rationale="generic click; gateway consultation preferred",
            used_llm=False,
        )

    if primary.kind == RawEventKind.KEYDOWN:
        return ClassifiedAction(
            intent=Intent.CONFIRM,
            action_label=primary.payload.get("extra", {}).get("key", "key"),
            confidence=0.60,
            rationale="keydown (Enter/Tab/Esc) treated as confirm",
            used_llm=False,
        )

    return None


def _classify_via_gateway(
    bundle: Bundle,
    gateway: LLMGateway,
    *,
    fallback: Optional[ClassifiedAction],
) -> ClassifiedAction:
    bundle_payload = _bundle_to_llm_input(bundle)
    rendered = INTENT_CLASSIFY_PROMPT.render(
        bundle_json=_compact_json(bundle_payload)
    )
    request = LLMRequest(
        prompt_id=INTENT_CLASSIFY_PROMPT.prompt_id,
        prompt_version=INTENT_CLASSIFY_PROMPT.version,
        rendered_prompt=rendered,
        input_payload={"bundle": bundle_payload},
        response_schema=INTENT_CLASSIFY_PROMPT.response_schema,
        llm_model_id=gateway.llm_model_id,
    )
    try:
        response = gateway.call(request)
    except Exception as e:
        if fallback is not None:
            fallback.flagged_for_review = True
            fallback.review_reasons.append(f"llm_call_failed: {e}")
            return fallback
        return ClassifiedAction(
            intent=Intent.CLICK_ACTION,
            action_label=None,
            confidence=0.30,
            rationale=f"llm_call_failed: {e}",
            used_llm=False,
            flagged_for_review=True,
            review_reasons=[f"llm_call_failed: {e}"],
        )

    out = response.structured_output
    intent_str = str(out.get("intent", "")).upper()
    try:
        intent = Intent(intent_str)
    except ValueError:
        return ClassifiedAction(
            intent=Intent.CLICK_ACTION,
            action_label=None,
            confidence=0.30,
            rationale=f"llm returned unknown intent {intent_str!r}",
            used_llm=True,
            llm_call_id=response.call_id,
            flagged_for_review=True,
            review_reasons=[f"unknown_llm_intent:{intent_str}"],
        )

    confidence = float(out.get("confidence", 0.0))
    action_label = out.get("action_label")
    if isinstance(action_label, str) and not action_label.strip():
        action_label = None

    target = bundle.primary.target
    field_hint = (
        _field_label_hint(target)
        if intent in (Intent.SET_FIELD, Intent.PICK_OPTION)
        else None
    )
    value_hint = (
        _value_hint(target)
        if intent in (Intent.SET_FIELD, Intent.PICK_OPTION)
        else None
    )

    return ClassifiedAction(
        intent=intent,
        action_label=action_label,
        confidence=confidence,
        rationale=str(out.get("rationale_summary", "llm")),
        used_llm=True,
        llm_call_id=response.call_id,
        field_label_hint=field_hint,
        value_hint=value_hint,
        flagged_for_review=confidence < 0.55,
        review_reasons=(["low_llm_confidence"] if confidence < 0.55 else []),
    )


def _label_hint(target: Optional[ElementInfo]) -> Optional[str]:
    if target is None:
        return None
    return target.aria_label or target.text or target.name or None


def _field_label_hint(target: Optional[ElementInfo]) -> Optional[str]:
    if target is None:
        return None
    return target.aria_label or target.name or target.id or None


def _value_hint(target: Optional[ElementInfo]) -> Optional[str]:
    if target is None:
        return None
    val = target.value
    if val is None or val == "":
        return None
    return val


def _looks_like_picker(target: ElementInfo) -> bool:
    tag = (target.tag or "").lower()
    role = (target.role or "").lower()
    if tag == "select":
        return True
    if "combobox" in role or "listbox" in role or "option" in role:
        return True
    return False


def _bundle_to_llm_input(bundle: Bundle) -> dict[str, object]:
    """Compact representation of a bundle for LLM consumption."""
    target = bundle.primary.target
    target_repr: Optional[dict[str, object]] = None
    if target is not None:
        target_repr = {
            "tag": target.tag,
            "id": target.id,
            "name": target.name,
            "type": target.type,
            "role": target.role,
            "aria_label": target.aria_label,
            "text": target.text,
            "value": (target.value[:64] if target.value else None),
        }
    return {
        "bundle_id": bundle.bundle_id,
        "primary_kind": bundle.primary.kind.value,
        "url": bundle.primary_url,
        "target": target_repr,
        "supporting_kinds": [e.kind.value for e in bundle.supporting],
        "event_count": len(bundle.events),
    }


def _compact_json(d: dict[str, object]) -> str:
    from workflow_intel.common.canonical_json import canonical_dumps

    return canonical_dumps(d)
