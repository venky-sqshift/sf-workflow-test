"""Workflow Intel exception hierarchy.

All raised errors should derive from `LatticeError`. The historical name
is preserved as the base class because every package already imports it.
"""

from __future__ import annotations


class LatticeError(Exception):
    """Base for all Workflow Intel errors."""


class SchemaError(LatticeError):
    """Schema validation or migration failure."""


class UnknownSchemaVersion(SchemaError):
    """Persisted artifact has a schema version this build cannot read."""


class MigrationError(SchemaError):
    """A registered migration failed or is missing."""


class IdentityError(LatticeError):
    """An artifact ID does not match its content or carries the wrong prefix."""


class AdapterError(LatticeError):
    """A platform adapter failed."""


class EnvironmentRefused(LatticeError):
    """Executor refused to run against the given environment."""


class AmbiguityBlocked(LatticeError):
    """Operation cannot proceed due to unresolved ambiguity items."""


class ContractViolation(LatticeError):
    """A required-by-contract invariant was violated."""
