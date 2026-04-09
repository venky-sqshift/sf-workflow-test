"""PlatformAdapter abstract base class.

Adapters raise the *quality* of discovery, replay, and test data management.
They are NEVER required for the core engine to function — `GenericWebAdapter`
is the always-available fallback.

Forbidden imports inside adapters:
  - workflow_intel.interpreter.*   (adapters are libraries, not orchestrators)
  - workflow_intel.generator.*
  - workflow_intel.executor.runner (adapters are called BY the executor)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional

from workflow_intel.schemas._base import SchemaVer


@dataclass(frozen=True)
class EntityHint:
    """Hint passed to adapter.fetch_entity_metadata."""

    canonical_name: Optional[str] = None
    url: Optional[str] = None
    record_id: Optional[str] = None


@dataclass(frozen=True)
class StabilitySignal:
    """Adapter-supplied signals for `wait_for_stability`."""

    spinner_visible: bool
    inflight_request_count: int
    page_loaded: bool


@dataclass(frozen=True)
class TeardownResult:
    deleted_count: int
    failed_ids: list[str]
    duration_ms: int


class PlatformAdapter(ABC):
    """Abstract base. See docs/adapters/writing-an-adapter.md."""

    name: str
    version: SchemaVer

    # ---- detection ----------------------------------------------------------

    @abstractmethod
    def detect(self, page_context: dict[str, Any]) -> bool:
        """Return True iff this adapter recognizes the given page."""

    @abstractmethod
    def is_production(self, env_url: str) -> bool:
        """Return True iff `env_url` is a production environment."""

    # ---- discovery ----------------------------------------------------------

    @abstractmethod
    def normalize_url(self, url: str) -> Optional[dict[str, Any]]:
        """Return a normalized {entity, record_id, section, ...} or None."""

    @abstractmethod
    def fetch_entity_metadata(self, hint: EntityHint) -> Optional[dict[str, Any]]:
        """Return entity schema dict (S1) or None when not available."""

    def known_validation_patterns(self) -> list[str]:
        return []

    def locale_label_map(self) -> Optional[dict[str, str]]:
        return None

    def stable_attribute_hints(self) -> list[str]:
        return []

    def shadow_dom_strategy(self) -> str:
        return "default"

    def wants_shadow_dom_piercing(self) -> bool:
        """Whether this adapter wants the recorder's observer.js to walk
        open shadow roots and attach event listeners inside them.

        Default: False. Adapters whose target apps use Web Components
        (Lightning, Stencil, Ionic, etc.) should override and return True.
        Operators can also force this on with `--pierce-shadow-dom` on
        the `record` command.
        """
        return False

    # ---- runtime ------------------------------------------------------------

    def stability_signals(self, page: Any) -> StabilitySignal:
        return StabilitySignal(
            spinner_visible=False, inflight_request_count=0, page_loaded=True
        )

    def query_record(self, entity: str, record_id: str) -> Optional[dict[str, Any]]:
        return None

    def create_record(self, entity: str, fields: dict[str, Any]) -> Optional[str]:
        return None

    def delete_records(self, filter_expr: dict[str, Any]) -> int:
        return 0

    # ---- test data ----------------------------------------------------------

    def supports_external_id(self, entity: str) -> bool:
        return False

    def teardown(self, run_id: str) -> TeardownResult:
        return TeardownResult(deleted_count=0, failed_ids=[], duration_ms=0)
