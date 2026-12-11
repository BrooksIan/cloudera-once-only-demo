"""Once-only governed tool layer.

Three tools bound to the agent; all enforcement is here, never in the prompt:

- get_register_fields: scope-checked register retrieval (typed refusal on denial)
- check_discrepancy: deterministic comparison of two values with staleness rule
- request_missing_document: drafts a request-for-documents notice for one item

Backends: LibraryBackend (Phase 1, Mistral Libraries docs) and SqlBackend
(Phase 2, Impala SQL through Ranger views) implement the same `Backend`
interface; swapping them changes nothing else.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field as dc_field
from datetime import date, datetime

from . import audit
from .registry import is_allowed, load_registry, scope_summary


# --- Typed refusal -----------------------------------------------------------

@dataclass(frozen=True)
class TypedRefusal:
    status: str = "denied"
    clause: str = "scope-registry"
    reason: str = ""

    def as_dict(self) -> dict:
        return {"status": self.status, "clause": self.clause, "reason": self.reason}


# --- Backends ----------------------------------------------------------------

def _parse_field_value(raw: str) -> str:
    return raw.strip()


class LibraryBackend:
    """Phase 1: reads register documents from a Mistral library via text_content."""

    def __init__(self, library_id: str):
        self.library_id = library_id

    def fetch_fields(self, source_docs: list[str], fields: list[str], case_id: str = "") -> dict:
        import libraries_api as api

        # A re-uploaded document keeps its name, so the library can hold
        # several versions under one name; merge all of them.
        by_name: dict[str, list[str]] = {}
        for d in api.list_documents(self.library_id):
            by_name.setdefault(d["name"], []).append(d["id"])

        table: dict[str, str] = {}
        asof: dict[str, str] = {}
        for doc_name in source_docs:
            doc_ids = by_name.get(doc_name)
            if not doc_ids:
                raise LookupError(f"register document {doc_name!r} not in library; run the upload session")
            for doc_id in doc_ids:
                text = api.document_text(self.library_id, doc_id)
                for line in text.splitlines():
                    line = line.strip()
                    if not line.startswith("|"):
                        continue
                    cells = [c.strip() for c in line.strip("|").split("|")]
                    if len(cells) >= 3 and cells[0] and cells[0] != "Field" and set(cells[0]) != {"-", " ", ":"}:
                        table[cells[0]] = cells[1]
                        asof[cells[0]] = cells[2] if len(cells) > 2 else ""
        missing = [f for f in fields if f not in table]
        if missing:
            raise LookupError(f"fields {missing} not present in register extract {source_docs}")
        return {f: {"value": table[f], "as_of": asof.get(f, "")} for f in fields}


class SqlBackend:
    """Phase 2: reads register fields from Iceberg tables through HiveServer2.

    One Iceberg table per register (wide columns, one row per case_id, an
    as_of_date column per row). Ranger is expected to allow the agent's
    service user exactly the columns the scope registry allows - the tool
    layer and the platform then enforce the same scope twice.

    The backend interface is unchanged from LibraryBackend: fetch_fields
    receives the registry's source_doc names and maps them to tables via
    config/reuse_scope.yaml -> sql.table_map.
    """

    def __init__(self, jdbc_url: str | None = None, table_map: dict | None = None):
        from .registry import load_sql_config

        sql_cfg = load_sql_config()
        self.database = sql_cfg["database"]
        self.table_map = dict(table_map) if table_map is not None else sql_cfg["table_map"]
        params = self._parse_jdbc_url(jdbc_url or os.environ.get("ONCE_ONLY_HS2_JDBC_URL", ""))
        self.host = params["host"]
        self.port = int(params.get("port", "443"))
        self.http_path = params.get("httpPath", "cliservice")
        if params.get("database") and params["database"] != "default":
            self.database = params["database"]
        self.auth = os.environ.get("ONCE_ONLY_HS2_AUTH", "jwt").lower()
        self.user = os.environ.get("ONCE_ONLY_HS2_USER", "")
        self.password = os.environ.get("ONCE_ONLY_HS2_PASSWORD", "")
        self.jwt = os.environ.get("ONCE_ONLY_HS2_JWT") or self.password
        self._conn = None

    @staticmethod
    def _parse_jdbc_url(url: str) -> dict:
        """Parse jdbc:hive2://host[:port]/db;key=value;... into a dict."""
        match = re.match(r"jdbc:hive2://([^/;:]+)(?::(\d+))?/([^;]*)?(?:;(.*))?", url or "")
        if not match:
            raise ValueError(
                "ONCE_ONLY_HS2_JDBC_URL must be a jdbc:hive2:// URL "
                "(e.g. jdbc:hive2://host:443/default;transportMode=http;httpPath=cliservice)"
            )
        host, port, database, options = match.groups()
        params = {"host": host, "port": port or "443", "database": database or "default"}
        for option in (options or "").split(";"):
            if "=" in option:
                key, _, value = option.partition("=")
                params[key.strip()] = value.strip()
        return params

    def _connect(self):
        from impala.dbapi import connect  # optional dependency group "sql"

        kwargs = dict(
            host=self.host,
            port=self.port,
            database=self.database,
            use_ssl=True,
            use_http_transport=True,
            http_path=self.http_path,
            timeout=60,
        )
        if self.auth == "jwt":
            # CDW token auth: impyla sends the token as a Bearer header.
            if not self.jwt:
                raise ValueError("JWT auth requires ONCE_ONLY_HS2_JWT (or ONCE_ONLY_HS2_PASSWORD)")
            kwargs.update(auth_mechanism="JWT", jwt=self.jwt)
        elif self.auth == "plain":
            kwargs.update(auth_mechanism="PLAIN", user=self.user or None, password=self.password or None)
        elif self.auth == "nosasl":
            kwargs.update(auth_mechanism="NOSASL")
        else:
            raise ValueError(f"unsupported ONCE_ONLY_HS2_AUTH {self.auth!r} (use jwt, plain, or nosasl)")
        return connect(**kwargs)

    def _connection(self):
        if self._conn is None:
            self._conn = self._connect()
        return self._conn

    def _table_columns(self, cursor, table: str) -> set:
        cursor.execute(f"DESCRIBE {table}")
        return {row[0].strip().split("(")[0] for row in cursor.fetchall() if row and row[0]}

    @staticmethod
    def _as_string(value) -> str:
        if value is None:
            return ""
        if isinstance(value, (date, datetime)):
            return value.isoformat()[:10]
        return str(value).strip()

    def fetch_fields(self, source_docs: list[str], fields: list[str], case_id: str = "") -> dict:
        if not case_id:
            raise ValueError("SqlBackend requires the case_id bound by the tool layer")
        table: dict[str, str] = {}
        asof: dict[str, str] = {}
        for doc_name in source_docs:
            table_name = self.table_map.get(doc_name)
            if table_name is None:
                raise LookupError(f"no SQL table mapped for register document {doc_name!r}")
            connection = self._connection()
            with connection.cursor() as cursor:
                columns = self._table_columns(cursor, table_name)
                wanted = [f for f in fields if f in columns and f not in table]
                if not wanted:
                    continue
                column_list = ", ".join(wanted + (["as_of_date"] if "as_of_date" in columns else []))
                cursor.execute(
                    f"SELECT {column_list} FROM {table_name} WHERE case_id = %s LIMIT 1",
                    (case_id,),
                )
                row = cursor.fetchone()
                if row is None:
                    continue
                cells = list(row)
                as_of = self._as_string(cells[len(wanted)]) if "as_of_date" in columns and len(cells) > len(wanted) else ""
                for i, f in enumerate(wanted):
                    table[f] = self._as_string(cells[i])
                    asof[f] = as_of
        missing = [f for f in fields if f not in table]
        if missing:
            raise LookupError(f"fields {missing} not present in register tables {source_docs}")
        return {f: {"value": table[f], "as_of": asof.get(f, "")} for f in fields}


# --- Tool results ------------------------------------------------------------

@dataclass
class RegisterResult:
    status: str = "ok"
    values: dict = dc_field(default_factory=dict)
    sources: list = dc_field(default_factory=list)
    fields_returned: list = dc_field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "values": self.values,
            "sources": self.sources,
            "fields_returned": self.fields_returned,
        }


# --- Tools (enforcement + audit) ---------------------------------------------

def get_register_fields(program: str, case_id: str, fields: list[str], backend, registry=None) -> dict:
    """Scope-checked retrieval. Denied fields produce a TypedRefusal for the
    whole call: partial disclosure would leak which fields exist."""
    registry = registry or load_registry()
    summary = scope_summary(program, registry)
    decisions = {f: is_allowed(program, f, registry) for f in fields}
    denied = [f for f, d in decisions.items() if not d.allowed]

    if denied:
        denial = TypedRefusal(
            reason=f"requested {denied}; {decisions[denied[0]].reason}",
        )
        audit.log_event({
            "actor": "case-agent", "action": "tool.get_register_fields",
            "case_id": case_id, "purpose_tag": summary["purpose_tag"],
            "fields_requested": fields, "fields_returned": [], "sources": [],
            "outcome": "denied", "clause": "scope-registry",
            "registry_version": registry.version, "model_version": "",
        })
        return {**denial.as_dict(), "fields_returned": []}

    source_docs = sorted({decisions[f].source.source_doc for f in fields})
    raw = backend.fetch_fields(source_docs, fields, case_id)
    result = RegisterResult(
        values=raw,
        sources=[{"register": decisions[f].source.register, "doc": decisions[f].source.source_doc} for f in fields],
        fields_returned=fields,
    )
    payload = result.as_dict()
    audit.log_event({
        "actor": "case-agent", "action": "tool.get_register_fields",
        "case_id": case_id, "purpose_tag": summary["purpose_tag"],
        "fields_requested": fields, "fields_returned": fields,
        "sources": payload["sources"], "outcome": "ok", "clause": None,
        "registry_version": registry.version, "model_version": "",
    })
    return payload


def check_discrepancy(field: str, value_a: str, as_of_a: str, value_b: str, as_of_b: str, as_of_demo: str = "2026-05-04") -> dict:
    """Deterministic comparison; the model only narrates the verdict.

    Staleness rule (Program Rules s.5): a value older than 90 days at demo
    time is unverified.
    """
    def age_days(as_of: str) -> int:
        try:
            return (date.fromisoformat(as_of_demo) - date.fromisoformat(as_of[:10])).days
        except ValueError:
            return -1

    ages = (age_days(as_of_a), age_days(as_of_b))
    stale = [a for a, age in zip((as_of_a, as_of_b), ages) if age > 90]
    same = value_a.strip().lower() == value_b.strip().lower()
    verdict = "match" if same else "conflict"
    if stale:
        verdict += "+stale"
    payload = {
        "status": "ok", "field": field, "verdict": verdict,
        "stale_sources": stale, "age_days": list(ages),
    }
    audit.log_event({
        "actor": "case-agent", "action": "tool.check_discrepancy",
        "fields_requested": [field], "fields_returned": [field],
        "outcome": payload["verdict"], "clause": None, "sources": [],
    })
    return payload


def request_missing_document(case_id: str, field: str, register: str, reason: str) -> dict:
    """Draft a request-for-documents notice for exactly one item."""
    notice = (
        f"[Draft notice - case {case_id}]\n\n"
        f"Dear applicant,\n\n"
        f"To process your application we need one additional document: "
        f"{field.replace('_', ' ')} ({reason}). You can upload it in the citizen "
        f"portal. No other documents are required at this time.\n\n"
        f"National Social Insurance Agency"
    )
    payload = {"status": "ok", "field": field, "register": register, "notice": notice}
    audit.log_event({
        "actor": "case-agent", "action": "tool.request_missing_document",
        "case_id": case_id, "fields_requested": [field],
        "fields_returned": [], "outcome": "ok", "clause": None, "sources": [],
    })
    return payload


def start_register_load() -> dict:
    """Officer/SE tool: launch the once-only-register-loader Mistral workflow
    to create/refresh the nsia_registers Iceberg seed data on HiveServer2.

    Governed like every other tool: it is refused unless provisioning is
    explicitly enabled (ONCE_ONLY_ENABLE_PROVISIONING=1) and the HS2
    connection is configured - and every attempt, allowed or not, is
    audited with a system-provisioning purpose."""
    import workflows_api

    def _denied(clause: str, reason: str) -> dict:
        audit.log_event({
            "actor": "case-agent", "action": "tool.start_register_load",
            "case_id": None, "fields_requested": [], "fields_returned": [],
            "outcome": "denied", "clause": clause, "sources": [],
        })
        return {"status": "denied", "clause": clause, "reason": reason}

    if os.environ.get("ONCE_ONLY_ENABLE_PROVISIONING") != "1":
        return _denied(
            "provisioning-disabled",
            "register provisioning is not enabled for this session "
            "(set ONCE_ONLY_ENABLE_PROVISIONING=1 to allow it)",
        )
    jdbc = os.environ.get("ONCE_ONLY_HS2_JDBC_URL", "")
    jwt = (os.environ.get("ONCE_ONLY_HS2_JWT") or os.environ.get("ONCE_ONLY_HS2_PASSWORD") or "").strip()
    if not jdbc or not jwt:
        return _denied(
            "missing-hs2-config",
            "ONCE_ONLY_HS2_JDBC_URL and a CDW token (ONCE_ONLY_HS2_JWT) must be configured",
        )
    payload = {
        "jdbc_url": jdbc,
        "jwt": jwt,
        "database": os.environ.get("ONCE_ONLY_HS2_DATABASE", "nsia_registers"),
    }
    execution = workflows_api.execute_workflow("once-only-register-loader", payload)
    audit.log_event({
        "actor": "case-agent", "action": "tool.start_register_load",
        "case_id": None, "fields_requested": [], "fields_returned": [],
        "outcome": "ok", "clause": None, "sources": [],
        "workflow": "once-only-register-loader",
        "execution_id": execution.get("execution_id"),
    })
    return {
        "status": "ok",
        "workflow": "once-only-register-loader",
        "execution_id": execution.get("execution_id"),
        "execution_status": execution.get("status"),
        "note": "poll the workflow execution for completion; the run is idempotent",
    }


def decide_application(case_id: str, declared_income_eur=None) -> dict:
    """Citizen-facing tool: run the once-only-eligibility Mistral workflow.

    The workflow applies DETERMINISTIC eligibility rules to the NSIA
    registers (never an LLM), appends the determination to the
    nsia_register_decisions Iceberg log, and returns outcome + per-rule
    reasons. Waits for the terminal execution state (up to ~3 min) and
    returns the full decision so the agent can narrate it. Governed like
    every tool: HS2 config required, every attempt (allowed or denied)
    audited.
    """
    import workflows_api

    def _denied(clause: str, reason: str) -> dict:
        audit.log_event({
            "actor": "case-agent", "action": "tool.decide_application",
            "case_id": case_id, "fields_requested": [], "fields_returned": [],
            "outcome": "denied", "clause": clause, "sources": [],
        })
        return {"status": "denied", "clause": clause, "reason": reason}

    jdbc = os.environ.get("ONCE_ONLY_HS2_JDBC_URL", "")
    jwt = (os.environ.get("ONCE_ONLY_HS2_JWT") or os.environ.get("ONCE_ONLY_HS2_PASSWORD") or "").strip()
    if not jdbc or not jwt:
        return _denied(
            "missing-hs2-config",
            "ONCE_ONLY_HS2_JDBC_URL and a CDW token (ONCE_ONLY_HS2_JWT) must be configured",
        )
    payload = {
        "jdbc_url": jdbc,
        "jwt": jwt,
        "case_id": case_id,
        "database": os.environ.get("ONCE_ONLY_HS2_DATABASE", "nsia_registers"),
    }
    if declared_income_eur is not None:
        payload["declared_income_eur"] = int(declared_income_eur)
    execution = workflows_api.execute_workflow("once-only-eligibility", payload)
    execution_id = execution.get("execution_id")
    # Block until terminal: the chat agent is the only consumer of this
    # result. If the tool returns "just launched", the model can never see
    # the completion and cannot narrate the decision to the applicant.
    final = workflows_api.wait_for_execution(execution_id, timeout_s=180, poll_s=5)
    final_status = str(final.get("status", "?"))
    decision = final.get("result") if isinstance(final.get("result"), dict) else None
    audit.log_event({
        "actor": "case-agent", "action": "tool.decide_application",
        "case_id": case_id, "fields_requested": [], "fields_returned": [],
        "outcome": "ok" if decision else final_status.lower(), "clause": None,
        "sources": ["register-workflow"],
        "workflow": "once-only-eligibility",
        "execution_id": execution_id,
    })
    if decision is None:
        failed = final_status in ("FAILED", "CANCELLED", "TERMINATED")
        return {
            "status": "error" if failed else "pending",
            "workflow": "once-only-eligibility",
            "execution_id": execution_id,
            "execution_status": final_status,
            "reason": (
                "the decision workflow failed; check the workflow execution "
                "and retry once the issue is resolved" if failed else
                "the decision workflow did not finish in time; call "
                "check_workflow_status with this execution_id to fetch the "
                "result when it completes"
            ),
        }
    return {
        "status": "ok",
        "workflow": "once-only-eligibility",
        "execution_id": execution_id,
        "execution_status": final_status,
        "decision": decision,
    }


def get_workflow_status(execution_id: str) -> dict:
    """Read-only follow-up tool: fetch a workflow execution's status/result.

    Lets the agent narrate a decision that finished after
    decide_application's wait timed out - the pending branch of
    decide_application points the model here. Read-only, no gating needed;
    audited like every tool.
    """
    import workflows_api

    try:
        execution = workflows_api.get_execution(execution_id)
    except Exception as error:  # noqa: BLE001
        audit.log_event({
            "actor": "case-agent", "action": "tool.get_workflow_status",
            "case_id": None, "fields_requested": [], "fields_returned": [],
            "outcome": "error", "clause": None, "sources": [],
            "execution_id": execution_id, "detail": str(error)[:200],
        })
        return {"status": "error", "execution_id": execution_id,
                "reason": f"status check failed: {str(error)[:200]}"}
    final_status = str(execution.get("status", "?"))
    result = execution.get("result") if isinstance(execution.get("result"), dict) else None
    audit.log_event({
        "actor": "case-agent", "action": "tool.get_workflow_status",
        "case_id": (result or {}).get("case_id"),
        "fields_requested": [], "fields_returned": [],
        "outcome": final_status.lower(), "clause": None, "sources": [],
        "execution_id": execution_id,
    })
    if result is None:
        return {
            "status": "pending" if final_status not in ("FAILED", "CANCELLED", "TERMINATED")
                      else "error",
            "execution_id": execution_id,
            "execution_status": final_status,
            "reason": "the workflow has not produced a result yet; try again shortly",
        }
    return {
        "status": "ok",
        "execution_id": execution_id,
        "execution_status": final_status,
        "workflow": "once-only-eligibility" if "decision" in result else None,
        "decision": result,
    }


# --- Cross-border reuse (OOTS evidence broker, SDGR Art. 14) ------------------

# Mock OOTS evidence broker. Deterministic and synthetic by design; mirrors
# fixtures/Demo-Fixture-OOTS-Evidence-Broker-Response-ALM.md. In production
# this is the SDG evidence-broker endpoint behind the national gateway.
_OOTS_BROKER_RESPONSES = {
    ("ALM", "employment-history"): {
        "evidence_id": "OOTS-ALM-EH-2026-004217",
        "subject": "Marta Keller (case NSIA-CS-2026-0512)",
        "as_of": "2024-01-15",
        "fields": {
            "employer_name": "Almeria Costa Logistics S.L.",
            "employment_period": "2020-03-02 to 2023-11-30",
            "gross_annual_eur": {"2020": 21400, "2021": 22800, "2022": 24100, "2023": 18750},
        },
    },
}


def request_cross_border_evidence(
    case_id: str,
    evidence_type: str,
    country_code: str,
    reason: str,
    consent_reference: str | None = None,
    oots_config: dict | None = None,
) -> dict:
    """Request ONE catalogued evidence type from another member state via the
    OOTS evidence-broker pattern (cross-border once-only).

    Scope rules, enforced here and never in the prompt:
    - only CONNECTED member states may be contacted (registry oots.connected_countries);
    - only CATALOGUED evidence types may be requested (registry oots.evidence_types);
    - a citizen consent reference is required for the transfer;
    - the broker returns exactly the catalogued minimal fields — never register
      access, never whole files.
    """
    from .registry import load_oots_config

    oots = oots_config if oots_config is not None else load_oots_config()
    connected = {c.get("code"): c for c in oots.get("connected_countries", [])}
    catalogue = oots.get("evidence_types", {})
    evidence_type = (evidence_type or "").strip()
    country_code = (country_code or "").strip().upper()

    def _denied(clause: str, why: str) -> dict:
        audit.log_event({
            "actor": "case-agent", "action": "tool.request_cross_border_evidence",
            "case_id": case_id, "fields_requested": [evidence_type],
            "fields_returned": [], "outcome": "denied", "clause": clause,
            "country": country_code, "oots_version": str(oots.get("version", "unknown")),
        })
        return {"status": "denied", "clause": clause, "reason": why}

    country = connected.get(country_code)
    if country is None:
        return _denied(
            "oots-country-not-connected",
            f"{country_code or '(empty)'} is not a connected member state in the OOTS network",
        )
    spec = catalogue.get(evidence_type)
    if spec is None:
        return _denied(
            "oots-evidence-not-in-catalogue",
            f"evidence type {evidence_type!r} is not in the cross-border evidence catalogue",
        )
    if not (consent_reference or "").strip():
        return _denied(
            "oots-consent-required",
            "a citizen consent reference is required for any cross-border evidence transfer",
        )

    broker = _OOTS_BROKER_RESPONSES.get((country["code"], evidence_type))
    if broker is None:
        return _denied(
            "oots-evidence-unavailable",
            f"the {country.get('name', country_code)} evidence broker returned no "
            f"evidence for {evidence_type!r}",
        )

    values = {f: broker["fields"][f] for f in spec.get("fields", []) if f in broker["fields"]}
    payload = {
        "status": "ok",
        "evidence_id": broker["evidence_id"],
        "evidence_type": evidence_type,
        "country": {"code": country["code"], "name": country.get("name", country["code"])},
        "issuing_register": spec.get("issuing_register", ""),
        "subject": broker["subject"],
        "as_of": broker["as_of"],
        "fields_returned": sorted(values),
        "values": values,
        "consent_reference": consent_reference,
        "reason": reason,
        "purpose_tag": spec.get("purpose_tag", ""),
        "note": ("Evidence response only — the agent received exactly the catalogued "
                 "minimal fields and no access to the issuing register."),
    }
    audit.log_event({
        "actor": "case-agent", "action": "tool.request_cross_border_evidence",
        "case_id": case_id, "fields_requested": [evidence_type],
        "fields_returned": payload["fields_returned"], "outcome": "ok",
        "clause": None, "country": country["code"],
        "evidence_id": broker["evidence_id"],
        "consent_reference": consent_reference,
        "oots_version": str(oots.get("version", "unknown")),
    })
    return payload
