"""Once-only governed agent tooling.

Enforcement layer for the once-only principle demo:
- registry: field-scope registry (config/reuse_scope.yaml) - the decision point
- tools_core: governed tools (scope-checked retrieval, deterministic
  discrepancy check, single-item document requests)
- audit: append-only audit trail middleware
- agent: Mistral agent loop with server-side program/case binding
"""

from .registry import is_allowed, load_registry, scope_summary, ScopeError
from .tools_core import TypedRefusal, LibraryBackend, SqlBackend

__all__ = [
    "is_allowed", "load_registry", "scope_summary", "ScopeError",
    "TypedRefusal", "LibraryBackend", "SqlBackend",
]
