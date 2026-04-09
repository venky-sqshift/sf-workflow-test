"""Salesforce Lightning adapter — minimal MVP scaffold.

Implements only `detect`, `is_production`, and `normalize_url` for now.
Everything else inherits from PlatformAdapter defaults.
"""

from __future__ import annotations

import re
from typing import Any, Optional
from urllib.parse import urlparse

from workflow_intel.adapters.base import EntityHint, PlatformAdapter

_SF_HOST_PATTERNS = [
    re.compile(r"\.lightning\.force\.com$"),
    re.compile(r"\.my\.salesforce\.com$"),
    re.compile(r"\.salesforce\.com$"),
]
_SF_NONPROD_HOST_PATTERNS = [
    re.compile(r"\.sandbox\.my\.salesforce\.com$"),
    re.compile(r"\.scratch\.my\.salesforce\.com$"),
    re.compile(r"--[a-z0-9]+\.sandbox\.lightning\.force\.com$"),
    re.compile(r"--[a-z0-9]+\.scratch\.lightning\.force\.com$"),
]
_SF_RECORD_URL_RE = re.compile(
    r"^/lightning/r/(?P<entity>[A-Za-z0-9_]+)/(?P<record_id>[A-Za-z0-9]+)(/(?P<section>\w+))?$"
)
_SF_OBJECT_LIST_RE = re.compile(
    r"^/lightning/o/(?P<entity>[A-Za-z0-9_]+)/(?P<section>\w+)$"
)


class SalesforceLightningAdapter(PlatformAdapter):
    name = "salesforce_lightning"
    version = "0.6.1"

    def detect(self, page_context: dict[str, Any]) -> bool:
        url = page_context.get("url", "") if page_context else ""
        try:
            host = urlparse(url).hostname or ""
        except Exception:
            return False
        return any(p.search(host) for p in _SF_HOST_PATTERNS)

    def is_production(self, env_url: str) -> bool:
        try:
            host = urlparse(env_url).hostname or ""
        except Exception:
            return True  # fail closed
        if not any(p.search(host) for p in _SF_HOST_PATTERNS):
            return False  # not Salesforce at all
        if any(p.search(host) for p in _SF_NONPROD_HOST_PATTERNS):
            return False
        return True  # Salesforce host with no sandbox/scratch marker = prod

    def normalize_url(self, url: str) -> Optional[dict[str, Any]]:
        try:
            parsed = urlparse(url)
        except Exception:
            return None
        path = parsed.path
        m = _SF_RECORD_URL_RE.match(path)
        if m:
            return {
                "entity": m.group("entity"),
                "record_id": m.group("record_id"),
                "section": m.group("section"),
            }
        m = _SF_OBJECT_LIST_RE.match(path)
        if m:
            return {
                "entity": m.group("entity"),
                "record_id": None,
                "section": m.group("section"),
            }
        return None

    def fetch_entity_metadata(  # noqa: ARG002
        self, hint: EntityHint
    ) -> Optional[dict[str, Any]]:
        # Tooling/Metadata API client deferred to a later slice.
        return None

    def wants_shadow_dom_piercing(self) -> bool:
        """Lightning Web Components and Aura both heavily use shadow DOM.

        Without piercing, our document-level event listeners catch only
        composed events that escape the shadow root, which is a small
        fraction of LWC's actual user-input events. With piercing, we
        attach listeners INSIDE every open shadow root and dedupe via
        a per-event WeakSet.
        """
        return True

    def stable_attribute_hints(self) -> list[str]:
        """Attributes that are reasonably stable across Lightning renders.

        These are NOT data-* prefixed (which the generic anchor extractor
        already preserves) — these are LWC and Aura framework attributes
        whose values come from the underlying component metadata and
        survive most layout changes.
        """
        return [
            "lwc-host",
            "data-aura-id",
            "data-component-id",
            "data-recordid",
            "data-target-selection-name",
            "data-target-reveals",
        ]
