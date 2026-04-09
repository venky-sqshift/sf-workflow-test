"""Discovery — builds DomainModelVersions from interpreted SemanticActions.

Permitted to import the LLM Gateway via interpreter (validator forbids
discovery imports specifically because of this), but Discovery v0 does
NOT actually call any LLM. Reconciliation is fully deterministic.
"""

DISCOVERY_VERSION = "0.7.0"
