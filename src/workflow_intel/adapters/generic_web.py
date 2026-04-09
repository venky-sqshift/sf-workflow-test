"""GenericWebAdapter — the always-available fallback adapter."""

from __future__ import annotations

from typing import Any, Optional

from workflow_intel.adapters.base import EntityHint, PlatformAdapter


class GenericWebAdapter(PlatformAdapter):
    name = "generic_web"
    version = "0.6.1"

    def detect(self, page_context: dict[str, Any]) -> bool:  # noqa: ARG002
        return True

    def is_production(self, env_url: str) -> bool:  # noqa: ARG002
        # Generic adapter cannot tell. Conservatively assume non-production
        # ONLY if the operator opted in via env_kind. The executor's
        # env_guard performs the actual gating.
        return False

    def normalize_url(self, url: str) -> Optional[dict[str, Any]]:  # noqa: ARG002
        return None

    def fetch_entity_metadata(  # noqa: ARG002
        self, hint: EntityHint
    ) -> Optional[dict[str, Any]]:
        return None
