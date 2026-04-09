"""Interpreter — lifts RawTrace events into SemanticAction streams.

The interpreter is the only package (besides discovery) permitted to
import the LLM Gateway. The validator and executor are forbidden from
importing this package; see scripts/check_import_boundaries.py.
"""

INTERPRETER_VERSION = "0.6.1"
