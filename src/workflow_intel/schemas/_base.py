"""Shared schema primitives. Imported by every other schema module.

This module is dependency-light by design. It must NOT import anything from
workflow_intel.* outside of `workflow_intel.common.*`.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

# Content-hash typed alias. The regex matches the prefix table in
# common.hash_utils.PREFIXES. The `rv` prefix exists for raw-event references
# inside SemanticAction.raw_event_ids.
ContentHash = Annotated[
    str,
    Field(pattern=r"^(sa|ss|sd|tc|as|wg|wn|we|ev|rt|rv|en|fl|rl|pr|dm)_[a-f0-9]{32}$"),
]

# Confidence in [0.0, 1.0]. Used everywhere a fact has uncertainty.
Confidence = Annotated[float, Field(ge=0.0, le=1.0)]

# Schema version, semver-formatted.
SchemaVer = Annotated[str, Field(pattern=r"^\d+\.\d+\.\d+$")]

# ULID for opaque session-scoped identifiers (recordings, runs).
ULID = Annotated[str, Field(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")]


class StrictModel(BaseModel):
    """Base for all Workflow Intel schemas.

    Configuration:
      - extra='forbid'      → unknown fields are an error
      - frozen=True         → instances are immutable post-construction
      - validate_assignment → guards against in-place mutation tricks
      - populate_by_name    → allow alias-based loading where needed
    """

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        validate_assignment=True,
        populate_by_name=True,
    )
