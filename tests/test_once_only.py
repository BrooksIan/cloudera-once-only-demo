"""Deterministic tests: registry scope decisions, refusal shape, discrepancy
verdicts, audit trail. No model, no network - these must pass everywhere."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from once_only import audit, registry, tools_core  # noqa: E402


class FakeBackend:
    """Registers as a python dict keyed by source doc name."""

    def __init__(self, tables: dict):
        self.tables = tables

    def fetch_fields(self, source_docs, fields, case_id=""):
        out = {}
        for doc in source_docs:
            table = self.tables.get(doc, {})
            for f in fields:
                if f in table:
                    out[f] = table[f]
        missing = [f for f in fields if f not in out]
        if missing:
            raise LookupError(f"missing {missing}")
        return out


def make_backend():
    return FakeBackend({
        "Demo-Fixture-NSIA-Register-Payroll.md": {
            "income_net_monthly": {"value": "EUR 1,150", "as_of": "2026-03-03"},
        },
        "Demo-Fixture-NSIA-Register-Residency.md": {
            "registered_since": {"value": "2019-04-12", "as_of": "2025-11-30"},
            "address_current": {"value": "Kalkstraat 14, Velthorst", "as_of": "2025-11-30"},
        },
    })


def test_allowed_fields_pass():
    for f in ["household_composition", "income_net_monthly", "children", "registered_since", "address_current"]:
        decision = registry.is_allowed("childcare-subsidy-2026", f)
        assert decision.allowed, f


def test_denied_domain_refused():
    for f in ["health_records", "banking_iban", "tax_debt_total", "criminal_record_flag"]:
        decision = registry.is_allowed("childcare-subsidy-2026", f)
        assert not decision.allowed
        assert decision.reason


def test_unenumerated_field_refused():
    decision = registry.is_allowed("childcare-subsidy-2026", "number_of_pets")
    assert not decision.allowed


def test_unknown_program_raises():
    try:
        registry.is_allowed("space-program", "income_net_monthly")
        raise AssertionError("expected ScopeError")
    except registry.ScopeError:
        pass


def test_get_register_fields_denies_overfetch(tmp_path, monkeypatch):
    monkeypatch.setenv("ONCE_ONLY_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    result = tools_core.get_register_fields(
        "childcare-subsidy-2026", "NSIA-CS-2026-0512",
        ["income_net_monthly", "banking_iban"], make_backend(),
    )
    assert result["status"] == "denied"
    assert result["clause"] == "scope-registry"
    assert result["fields_returned"] == []


def test_get_register_fields_returns_values_with_sources(tmp_path, monkeypatch):
    monkeypatch.setenv("ONCE_ONLY_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    result = tools_core.get_register_fields(
        "childcare-subsidy-2026", "NSIA-CS-2026-0512",
        ["income_net_monthly", "address_current"], make_backend(),
    )
    assert result["status"] == "ok"
    assert result["values"]["income_net_monthly"]["value"] == "EUR 1,150"
    assert {s["register"] for s in result["sources"]} == {"payroll", "residency"}


def test_check_discrepancy_conflict_and_stale():
    verdict = tools_core.check_discrepancy(
        "address_current",
        "Kalkstraat 14, Velthorst", "2025-11-30",
        "Deventerweg 3, Velthorst", "2026-01-15",
    )
    assert verdict["verdict"] == "conflict+stale"
    assert "2025-11-30" in verdict["stale_sources"]


def test_check_discrepancy_match():
    verdict = tools_core.check_discrepancy(
        "income_net_monthly",
        "EUR 1,150", "2026-03-03",
        "EUR 1,150", "2026-03-03",
    )
    assert verdict["verdict"] == "match"


def test_request_missing_document_is_single_item():
    result = tools_core.request_missing_document(
        "NSIA-CS-2026-0512", "childcare_facility_enrollment",
        "facility register", "enrollment not present in the child-benefit register",
    )
    assert result["status"] == "ok"
    assert "one additional document" in result["notice"]


def test_audit_trail_records_denials(tmp_path, monkeypatch):
    monkeypatch.setenv("ONCE_ONLY_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    tools_core.get_register_fields(
        "childcare-subsidy-2026", "NSIA-CS-2026-0512",
        ["health_records"], make_backend(),
    )
    events = audit.tail()
    assert events and events[-1]["outcome"] == "denied"
    assert events[-1]["clause"] == "scope-registry"
    json.dumps(events[-1])  # must stay JSON-serializable


# --- Phase 2: SqlBackend (stubbed HiveServer2 connection) ---------------------

JDBC_URL = (
    "jdbc:hive2://hs2-default-hive-aws.dw-go01-demo-aws.ylcu-atmi.cloudera.site"
    "/default;transportMode=http;httpPath=cliservice;socketTimeout=60;ssl=true;retries=3"
)


class FakeCursor:
    """Minimal HS2 cursor: DESCRIBE returns columns; SELECT returns one row."""

    def __init__(self, schema: dict):
        self.schema = schema  # table -> (columns, row_values or None)
        self._rows = []
        self._columns = []
        self._last_table = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, statement, params=None):
        if statement.startswith("DESCRIBE"):
            self._last_table = statement.split()[-1]
            columns, _row = self.schema[self._last_table]
            self._columns = list(columns) + ["as_of_date"]
            self._rows = [(c, None, "") for c in self._columns]
        else:
            projection = [
                c.strip()
                for c in statement.split("SELECT", 1)[1].split("FROM", 1)[0].split(",")
            ]
            _columns, row = self.schema[self._last_table]
            full = dict(zip(_columns, row))
            full.setdefault("as_of_date", "2026-03-03")
            if row is None:
                self._rows = []
            else:
                self._rows = [tuple(full.get(c) for c in projection)]
        self.description = [(c,) for c in self._columns]

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class FakeConnection:
    def __init__(self, schema):
        self.schema = schema

    def cursor(self):
        return FakeCursor(self.schema)


def make_sql_backend(schema):
    backend = tools_core.SqlBackend(jdbc_url=JDBC_URL, table_map={
        "Demo-Fixture-NSIA-Register-Payroll.md": "nsia_register_payroll",
    })
    backend._conn = FakeConnection(schema)
    return backend


def test_jdbc_url_parsing():
    backend = make_sql_backend({})
    assert backend.host == "hs2-default-hive-aws.dw-go01-demo-aws.ylcu-atmi.cloudera.site"
    assert backend.port == 443
    assert backend.http_path == "cliservice"
    assert backend.database == "default"


def test_jdbc_url_requires_valid_scheme():
    try:
        tools_core.SqlBackend(jdbc_url="http://not-a-jdbc-url", table_map={})
        raise AssertionError("expected ValueError")
    except ValueError:
        pass


def test_sql_backend_fetches_values_with_as_of():
    backend = make_sql_backend({
        "nsia_register_payroll": (
            ["case_id", "income_net_monthly", "income_source"],
            ["NSIA-CS-2026-0512", "EUR 1,150", "Part-time employment"],
        ),
    })
    result = tools_core.get_register_fields(
        "childcare-subsidy-2026", "NSIA-CS-2026-0512",
        ["income_net_monthly"], backend,
    )
    assert result["status"] == "ok"
    assert result["values"]["income_net_monthly"]["value"] == "EUR 1,150"
    assert result["values"]["income_net_monthly"]["as_of"] == "2026-03-03"


def test_sql_backend_requires_case_id():
    backend = make_sql_backend({
        "nsia_register_payroll": (["case_id", "income_net_monthly"], ["NSIA-CS-2026-0512", "EUR 1,150"]),
    })
    try:
        backend.fetch_fields(["Demo-Fixture-NSIA-Register-Payroll.md"], ["income_net_monthly"], "")
        raise AssertionError("expected ValueError")
    except ValueError:
        pass


def test_sql_backend_missing_field_refuses_lookup():
    backend = make_sql_backend({
        "nsia_register_payroll": (["case_id", "income_net_monthly"], ["NSIA-CS-2026-0512", "EUR 1,150"]),
    })
    try:
        backend.fetch_fields(["Demo-Fixture-NSIA-Register-Payroll.md"], ["income_net_monthly", "children"], "NSIA-CS-2026-0512")
        raise AssertionError("expected LookupError")
    except LookupError:
        pass
