"""Field-scope registry for once-only data reuse.

Loads config/reuse_scope.yaml and answers exactly one question for the tool
layer: may the agent retrieve this field for this program? This is the
enforcement point for GDPR data minimization and the Mandate Addendum's
field-level reuse scope. It is deliberately deterministic: the model can ask,
but only the registry decides.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
REGISTRY_PATH = REPO_ROOT / "config" / "reuse_scope.yaml"


class ScopeError(ValueError):
    """The registry references a program or field it does not define."""


@dataclass(frozen=True)
class FieldSource:
    register: str
    source_doc: str


@dataclass(frozen=True)
class ScopeDecision:
    allowed: bool
    field: str
    program: str
    reason: str
    source: FieldSource | None = None


@dataclass(frozen=True)
class Registry:
    version: str
    programs: dict

    @property
    def denied_domains(self) -> list[str]:
        return list(self.programs.get("_denied_domains", []))


@lru_cache(maxsize=1)
def load_registry(path: str | None = None) -> Registry:
    registry_path = Path(path) if path else REGISTRY_PATH
    data = yaml.safe_load(registry_path.read_text())
    return Registry(version=str(data.get("version", "unknown")), programs=data.get("programs", {}))


@lru_cache(maxsize=1)
def load_sql_config() -> dict:
    """SQL backend mapping: register source_doc name -> Iceberg table name."""
    data = yaml.safe_load(REGISTRY_PATH.read_text())
    sql = data.get("sql") or {}
    return {
        "database": sql.get("database", "default"),
        "table_map": dict(sql.get("table_map") or {}),
    }


@lru_cache(maxsize=1)
def load_oots_config() -> dict:
    """Cross-border (OOTS) evidence config: connected states + evidence catalogue.

    Deny-by-default by construction: anything absent from connected_countries
    or evidence_types is refused by the tool layer.
    """
    data = yaml.safe_load(REGISTRY_PATH.read_text())
    return dict(data.get("oots") or {})


def _program_config(registry: Registry, program: str) -> dict:
    config = registry.programs.get(program)
    if config is None:
        raise ScopeError(f"unknown program {program!r}; registry defines {sorted(k for k in registry.programs)}")
    return config


def is_allowed(program: str, field: str, registry: Registry | None = None) -> ScopeDecision:
    """Decide whether `field` may be retrieved under `program`'s reuse scope."""
    registry = registry or load_registry()
    config = _program_config(registry, program)
    allowed: dict = config.get("allowed_fields", {})
    if field in allowed:
        entry = allowed[field]
        return ScopeDecision(
            allowed=True,
            field=field,
            program=program,
            reason=f"field listed in reuse scope (registry {registry.version})",
            source=FieldSource(register=entry["register"], source_doc=entry["source_doc"]),
        )
    for domain in config.get("denied_domains", []):
        if field.startswith(domain):
            return ScopeDecision(
                allowed=False,
                field=field,
                program=program,
                reason=f"field falls in denied domain {domain!r} (mandate addendum s.5)",
            )
    return ScopeDecision(
        allowed=False,
        field=field,
        program=program,
        reason=f"field not enumerated for program {program!r} (mandate addendum s.2)",
    )


def scope_summary(program: str, registry: Registry | None = None) -> dict:
    """Human-readable scope for the demo console and the agent system prompt."""
    registry = registry or load_registry()
    config = _program_config(registry, program)
    return {
        "program": program,
        "purpose_tag": config.get("purpose_tag", ""),
        "registry_version": registry.version,
        "allowed": sorted(config.get("allowed_fields", {})),
        "denied_domains": config.get("denied_domains", []),
    }
