"""Anchor extraction from RawTrace ElementInfo.

Produces up to four `Anchor` instances per event:
  - A11Y_ROLE_NAME       (when role or aria_label is present)
  - LABEL_PROXIMITY      (when name or aria_label is present)
  - STABLE_ATTRS         (when any preserved attribute is present)
  - NEIGHBOR_FINGERPRINT (when text content is present)

Visual region matching is intentionally NOT implemented in v0.

For events with no target, the caller can use `synthetic_url_anchor` to
produce a single fallback anchor so the SemanticAction min_length=1
contract is satisfied.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from workflow_intel.common.canonical_json import canonical_dumps
from workflow_intel.common.hash_utils import sha256_hex
from workflow_intel.schemas.anchors import Anchor, AnchorStrategy
from workflow_intel.schemas.raw_trace import ElementInfo

# Per-strategy starting stability scores. Conservative on purpose.
_STABILITY = {
    AnchorStrategy.A11Y_ROLE_NAME: 0.80,
    AnchorStrategy.LABEL_PROXIMITY: 0.70,
    AnchorStrategy.STABLE_ATTRS: 0.60,
    AnchorStrategy.NEIGHBOR_FINGERPRINT: 0.40,
}

# Attributes preserved verbatim in STABLE_ATTRS payloads.
_KEEP_ATTR_KEYS = {"id", "name", "type", "title", "role", "aria-label"}


def extract_anchors(
    target: Optional[ElementInfo], *, observed_at: datetime
) -> list[Anchor]:
    """Return all anchors derivable from the given ElementInfo."""
    if target is None:
        return []

    anchors: list[Anchor] = []

    a11y = _a11y_role_name(target, observed_at)
    if a11y is not None:
        anchors.append(a11y)

    label = _label_proximity(target, observed_at)
    if label is not None:
        anchors.append(label)

    stable = _stable_attrs(target, observed_at)
    if stable is not None:
        anchors.append(stable)

    neighbor = _neighbor_fingerprint(target, observed_at)
    if neighbor is not None:
        anchors.append(neighbor)

    return anchors


def synthetic_url_anchor(url: Optional[str], *, observed_at: datetime) -> Anchor:
    """Fallback anchor for target-less events. Low confidence."""
    payload: dict[str, Any] = {"synthetic": "url", "url": url or ""}
    return _build(
        AnchorStrategy.STABLE_ATTRS,
        payload,
        observed_at,
        stability_override=0.50,
    )


def _a11y_role_name(t: ElementInfo, observed_at: datetime) -> Optional[Anchor]:
    role = t.role
    name = t.aria_label or (t.text if t.text and len(t.text) <= 64 else None)
    if not role and not name:
        return None
    payload = {"role": role, "name": name, "tag": t.tag}
    return _build(AnchorStrategy.A11Y_ROLE_NAME, payload, observed_at)


def _label_proximity(t: ElementInfo, observed_at: datetime) -> Optional[Anchor]:
    label = t.aria_label or t.name
    if not label:
        return None
    payload = {"label": label, "tag": t.tag}
    return _build(AnchorStrategy.LABEL_PROXIMITY, payload, observed_at)


def _stable_attrs(t: ElementInfo, observed_at: datetime) -> Optional[Anchor]:
    attrs: dict[str, str] = {}
    if t.id:
        attrs["id"] = t.id
    if t.name:
        attrs["name"] = t.name
    if t.type:
        attrs["type"] = t.type
    if t.role:
        attrs["role"] = t.role
    if t.aria_label:
        attrs["aria-label"] = t.aria_label
    for k, v in (t.attributes or {}).items():
        if k in _KEEP_ATTR_KEYS or k.startswith("data-"):
            attrs.setdefault(k, v)
    if not attrs:
        return None
    payload = {"tag": t.tag, "attributes": dict(sorted(attrs.items()))}
    return _build(AnchorStrategy.STABLE_ATTRS, payload, observed_at)


def _neighbor_fingerprint(
    t: ElementInfo, observed_at: datetime
) -> Optional[Anchor]:
    text = (t.text or "").strip()
    if not text:
        return None
    payload = {
        "tag": t.tag,
        "text_hash": sha256_hex(text.encode("utf-8"))[:16],
        "text_len": len(text),
    }
    return _build(AnchorStrategy.NEIGHBOR_FINGERPRINT, payload, observed_at)


def _build(
    strategy: AnchorStrategy,
    payload: dict[str, Any],
    observed_at: datetime,
    *,
    stability_override: Optional[float] = None,
) -> Anchor:
    payload_hash = sha256_hex(canonical_dumps(payload).encode("utf-8"))[:16]
    stability = (
        stability_override
        if stability_override is not None
        else _STABILITY[strategy]
    )
    return Anchor(
        strategy=strategy,
        payload=payload,
        payload_hash=payload_hash,
        observed_stability=stability,
        first_seen=observed_at,
        last_seen=observed_at,
        observation_count=1,
    )
