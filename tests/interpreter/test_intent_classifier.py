"""Intent classifier — heuristic-first, gateway-fallback."""

from __future__ import annotations

from workflow_intel.interpreter.intent_classifier import classify_bundle
from workflow_intel.interpreter.llm_gateway import (
    LLMGateway,
    MockLLMProvider,
    NullLLMProvider,
)
from workflow_intel.schemas.raw_trace import ElementInfo, RawEventKind
from workflow_intel.schemas.semantic_action import Intent

from tests.interpreter._fixtures import (
    make_bundle,
    make_event,
    save_button,
    text_input,
)


def _null_gateway() -> LLMGateway:
    return LLMGateway(provider=NullLLMProvider())


def _mock_gateway() -> LLMGateway:
    return LLMGateway(provider=MockLLMProvider())


def test_navigation_classifies_to_navigate_without_llm() -> None:
    bundle = make_bundle(make_event(0, RawEventKind.NAVIGATION))
    result = classify_bundle(bundle, _null_gateway())
    assert result.intent == Intent.NAVIGATE
    assert result.confidence >= 0.9
    assert result.used_llm is False


def test_change_on_text_input_classifies_to_set_field() -> None:
    target = text_input("Name", value="Acme")
    bundle = make_bundle(make_event(0, RawEventKind.CHANGE, target=target))
    result = classify_bundle(bundle, _null_gateway())
    assert result.intent == Intent.SET_FIELD
    assert result.field_label_hint == "Name"
    assert result.value_hint == "Acme"
    assert result.used_llm is False


def test_change_on_select_classifies_to_pick_option() -> None:
    target = ElementInfo(
        tag="select", name="Stage", aria_label="Stage", value="Qualified"
    )
    bundle = make_bundle(make_event(0, RawEventKind.CHANGE, target=target))
    result = classify_bundle(bundle, _null_gateway())
    assert result.intent == Intent.PICK_OPTION
    assert result.value_hint == "Qualified"


def test_save_click_classifies_to_submit_without_llm() -> None:
    bundle = make_bundle(make_event(0, RawEventKind.CLICK, target=save_button()))
    result = classify_bundle(bundle, _null_gateway())
    assert result.intent == Intent.SUBMIT
    assert result.used_llm is False


def test_cancel_click_classifies_to_dismiss() -> None:
    target = ElementInfo(tag="button", role="button", text="Cancel")
    bundle = make_bundle(make_event(0, RawEventKind.CLICK, target=target))
    result = classify_bundle(bundle, _null_gateway())
    assert result.intent == Intent.DISMISS
    assert result.used_llm is False


def test_generic_click_falls_through_to_gateway() -> None:
    target = ElementInfo(tag="div", text="Some thing")
    bundle = make_bundle(make_event(0, RawEventKind.CLICK, target=target))
    gateway = _mock_gateway()
    result = classify_bundle(bundle, gateway)
    assert result.used_llm is True
    assert result.llm_call_id is not None
