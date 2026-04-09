"""Shared primitive types: SourceRank, TypedValueKind, TypedValue."""

from __future__ import annotations

from enum import Enum
from typing import Optional, Union

from pydantic import Field

from workflow_intel.schemas._base import StrictModel


class SourceRank(str, Enum):
    S1_PLATFORM_METADATA = "S1"
    S2_NETWORK = "S2"
    S3_UI_OBSERVATION = "S3"
    S4_LLM_INFERENCE = "S4"


class TypedValueKind(str, Enum):
    STRING = "STRING"
    INTEGER = "INTEGER"
    DECIMAL = "DECIMAL"
    BOOLEAN = "BOOLEAN"
    DATE = "DATE"
    DATETIME = "DATETIME"
    PICKLIST = "PICKLIST"
    REFERENCE = "REFERENCE"
    CURRENCY = "CURRENCY"
    PERCENT = "PERCENT"
    NULL = "NULL"


class TypedValue(StrictModel):
    """A value with an explicit type and a canonical string form.

    `raw` is always present (the canonical string). `normalized` is the
    typed Python form when one exists. Currency/reference kinds carry
    additional required metadata.
    """

    kind: TypedValueKind
    raw: str = Field(max_length=4096)
    normalized: Optional[Union[str, int, float, bool]] = None
    currency_code: Optional[str] = None
    reference_entity: Optional[str] = None
    reference_id: Optional[str] = None
