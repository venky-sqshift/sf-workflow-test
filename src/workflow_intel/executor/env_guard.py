"""Production environment refusal. Imported by the executor before any replay."""

from __future__ import annotations

from workflow_intel.adapters.base import PlatformAdapter
from workflow_intel.common.errors import EnvironmentRefused


def assert_non_production(
    env_kind: str, env_url: str, adapter: PlatformAdapter
) -> None:
    """Raise EnvironmentRefused if the target looks like production.

    Two independent checks must both pass:
      1. env_kind must be one of {"sandbox", "scratch", "staging"}.
      2. adapter.is_production(env_url) must return False.
    """
    allowed = {"sandbox", "scratch", "staging"}
    if env_kind not in allowed:
        raise EnvironmentRefused(
            f"env_kind={env_kind!r} is not in {sorted(allowed)}; refusing to run."
        )
    if adapter.is_production(env_url):
        raise EnvironmentRefused(
            f"Adapter {adapter.name!r} reports {env_url!r} as production; "
            f"refusing to run."
        )
