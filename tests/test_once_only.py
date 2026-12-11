"""Deterministic tests: registry scope decisions, refusal shape, discrepancy
verdicts, audit trail. No model, no network - these must pass everywhere."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "mistral-workflow" / "apps" / "worker" / "src"))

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
    # the reuse-scope config's database (nsia_registers) wins over the
    # JDBC URL's /default initial-database segment
    assert backend.database == "nsia_registers"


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


def test_sql_backend_jwt_connect(monkeypatch):
    monkeypatch.setenv("ONCE_ONLY_HS2_AUTH", "jwt")
    monkeypatch.setenv("ONCE_ONLY_HS2_JWT", "token-abc")
    captured = {}
    import impala.dbapi as dbapi

    def fake_connect(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(dbapi, "connect", fake_connect)
    backend = tools_core.SqlBackend(jdbc_url=JDBC_URL, table_map={})
    backend._connect()
    assert captured["jwt"] == "token-abc"
    assert captured["auth_mechanism"] == "JWT"
    assert "user" not in captured and "password" not in captured


def test_sql_backend_missing_field_refuses_lookup():
    backend = make_sql_backend({
        "nsia_register_payroll": (["case_id", "income_net_monthly"], ["NSIA-CS-2026-0512", "EUR 1,150"]),
    })
    try:
        backend.fetch_fields(["Demo-Fixture-NSIA-Register-Payroll.md"], ["income_net_monthly", "children"], "NSIA-CS-2026-0512")
        raise AssertionError("expected LookupError")
    except LookupError:
        pass


# --- Phase 2: hosted endpoint + Agent Ops sink --------------------------------

def test_audit_stamps_trace_id(tmp_path, monkeypatch):
    monkeypatch.setenv("ONCE_ONLY_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    audit.set_trace_id("trace-123")
    try:
        audit.log_event({"action": "test", "outcome": "ok"})
    finally:
        audit.set_trace_id(None)
    event = audit.tail()[-1]
    assert event["trace_id"] == "trace-123"


def test_audit_forwards_to_ops_sink(tmp_path, monkeypatch):
    monkeypatch.setenv("ONCE_ONLY_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.setenv("ONCE_ONLY_OPS_URL", "http://ops-sink.invalid/events")
    posted = []

    class FakeResponse:
        status_code = 200

    import once_only.audit as audit_mod
    original_post = audit_mod.__dict__.get("post")  # not used; we patch httpx
    import httpx
    monkeypatch.setattr(httpx, "post", lambda url, json=None, timeout=None: posted.append((url, json)) or FakeResponse())
    audit.log_event({"action": "test", "outcome": "ok"})
    assert len(posted) == 1
    assert posted[0][0] == "http://ops-sink.invalid/events"
    assert posted[0][1]["action"] == "test"
    # a sink failure must never break the demo path
    def boom(*args, **kwargs):
        raise OSError("sink down")
    monkeypatch.setattr(httpx, "post", boom)
    audit.log_event({"action": "test2", "outcome": "ok"})  # must not raise
    assert audit.tail()[-1]["action"] == "test2"


def test_endpoint_health_and_audit_actions(tmp_path, monkeypatch):
    monkeypatch.setenv("ONCE_ONLY_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "3_model-once-only-endpoint"))
    import endpoint

    health = endpoint.api_wrapper({"action": "health"})
    assert health["status"] == "ok"
    assert health["case_id"] == "NSIA-CS-2026-0512"

    result = endpoint.api_wrapper({"action": "audit", "limit": 10})
    assert result["status"] == "ok" and result["events"] == []

    removed = endpoint.api_wrapper({"action": "reset"})
    assert removed == {"status": "ok", "removed": 0}

    error = endpoint.api_wrapper({"action": "run"})
    assert error["status"] == "error"


def test_endpoint_run_stamps_trace_and_returns_events(tmp_path, monkeypatch):
    monkeypatch.setenv("ONCE_ONLY_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "3_model-once-only-endpoint"))
    import endpoint

    def fake_run(message, backend, history=None):
        audit.log_event({"action": "tool.get_register_fields", "outcome": "ok"})
        return {"final": "draft", "tool_events": [{"tool": "get_register_fields"}],
                "messages": history or [] + [{"role": "user", "content": message}]}

    monkeypatch.setattr(endpoint, "run_agent", fake_run)
    monkeypatch.setattr(endpoint, "_build_backend", lambda: object())
    result = endpoint.api_wrapper({"action": "run", "message": "pre-fill please"})
    assert result["status"] == "ok"
    assert result["trace_id"]
    assert result["final"] == "draft"
    # the event emitted during the run carries the endpoint's trace id
    event = audit.tail()[-1]
    assert event["trace_id"] == result["trace_id"]
    # and the trace is cleared after the run
    assert audit.current_trace_id() is None


def test_start_register_load_denied_when_disabled(tmp_path, monkeypatch):
    monkeypatch.setenv("ONCE_ONLY_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.delenv("ONCE_ONLY_ENABLE_PROVISIONING", raising=False)
    result = tools_core.start_register_load()
    assert result["status"] == "denied"
    assert result["clause"] == "provisioning-disabled"


def test_start_register_load_denied_when_hs2_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("ONCE_ONLY_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.setenv("ONCE_ONLY_ENABLE_PROVISIONING", "1")
    monkeypatch.delenv("ONCE_ONLY_HS2_JDBC_URL", raising=False)
    monkeypatch.delenv("ONCE_ONLY_HS2_JWT", raising=False)
    monkeypatch.delenv("ONCE_ONLY_HS2_PASSWORD", raising=False)
    result = tools_core.start_register_load()
    assert result["status"] == "denied"
    assert result["clause"] == "missing-hs2-config"


def test_start_register_load_launches_workflow(tmp_path, monkeypatch):
    monkeypatch.setenv("ONCE_ONLY_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.setenv("ONCE_ONLY_ENABLE_PROVISIONING", "1")
    monkeypatch.setenv("ONCE_ONLY_HS2_JDBC_URL", "jdbc:hive2://hs2.example/default")
    monkeypatch.setenv("ONCE_ONLY_HS2_JWT", "token-abc")
    monkeypatch.setenv("ONCE_ONLY_HS2_DATABASE", "nsia_registers")

    import workflows_api

    calls = []

    def fake_execute(name, payload):
        calls.append((name, payload))
        return {"execution_id": "exec-42", "status": "running"}

    monkeypatch.setattr(workflows_api, "execute_workflow", fake_execute)
    result = tools_core.start_register_load()
    assert result["status"] == "ok"
    assert result["execution_id"] == "exec-42"
    assert calls[0][0] == "once-only-register-loader"
    assert calls[0][1]["jwt"] == "token-abc"
    assert calls[0][1]["database"] == "nsia_registers"


def test_agent_base_url_adds_missing_scheme(monkeypatch):
    from once_only import agent

    monkeypatch.setenv("MISTRAL_BASE_URL", "api.example.com")
    assert agent._base_url() == "https://api.example.com"


def test_registrar_status_maps_http_states(monkeypatch):
    import httpx as httpx_mod

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import workflow_registrar

    monkeypatch.delenv("ONCE_ONLY_WORKFLOW_DEPLOYMENT", raising=False)
    monkeypatch.setenv("MISTRAL_BASE_URL", "https://api.example.com")
    monkeypatch.setenv("MISTRAL_API_KEY", "key-123")

    class FakeResponse:
        def __init__(self, code, payload=None):
            self.status_code = code
            self.text = ""
            self._payload = payload or {}

        def json(self):
            return self._payload

    active_payload = {"is_active": True, "active_worker_count": 1}
    for code, payload, expected in (
        (200, active_payload, "active"),
        (200, {"is_active": True, "active_worker_count": 0}, "registered"),
        (404, {}, "not-registered"),
        (401, {}, "unauthorized"),
    ):
        monkeypatch.setattr(
            httpx_mod,
            "get",
            lambda url, headers=None, timeout=None, code=code, payload=payload: FakeResponse(code, payload),
        )
        assert workflow_registrar.registration_status()["state"] == expected


def test_auto_register_disabled_by_env(monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import workflow_registrar

    monkeypatch.setenv("ONCE_ONLY_AUTO_REGISTER", "0")
    monkeypatch.setenv("MISTRAL_API_KEY", "key")
    before = workflow_registrar.current_state()["phase"]
    workflow_registrar.auto_register_if_needed()
    assert workflow_registrar.current_state()["phase"] == before


def test_key_doctor_fingerprint_and_source(tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import key_doctor

    assert key_doctor.fingerprint("ABCDEFGH12") == "ABCD...12 (len 10)"
    assert key_doctor.fingerprint("") == "NOT SET"

    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    assert key_doctor.key_source("") == "nowhere - no key visible to this session"

    env_file = tmp_path / ".env"
    env_file.write_text("MISTRAL_API_KEY=wxyz1234\n")
    assert ".env fallback" in key_doctor.key_source("")
    assert key_doctor.read_env_keys(env_file)["MISTRAL_API_KEY"] == "wxyz1234"

    monkeypatch.setenv("MISTRAL_API_KEY", "abcd1234")
    assert "session environment" in key_doctor.key_source("abcd1234")


def test_key_doctor_probe_reports_rejection(monkeypatch):
    import httpx as httpx_mod

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import key_doctor

    class FakeResponse:
        status_code = 401
        text = '{"detail":"Unauthorized"}'

    monkeypatch.setattr(httpx_mod, "get", lambda url, headers=None, timeout=None: FakeResponse())
    result = key_doctor.probe("api.example.com", "bad-key")
    assert result["ok"] is False
    assert result["status"] == 401

    monkeypatch.setenv("MISTRAL_BASE_URL", "https://api.example.com")
    monkeypatch.setenv("MISTRAL_API_KEY", "abcd1234")
    report = key_doctor.diagnose(quiet=True)
    assert "REJECTED" in report["fix"] or "rejected" in report["fix"]


class TestEligibilityRules:
    """The rule engine must stay deterministic and pure (no I/O)."""

    def _registers(self, **overrides):
        base = {
            "residency": {
                "residency_status": "Registered, continuous",
                "health_sanction_flag": "clear",
            },
            "payroll": {
                "income_net_monthly": "EUR 1,150",
                "income_stable_months": "14",
            },
            "child_benefit": {
                "children": "Two children, aged 7 and 11",
                "childcare_enrollments": "None recorded",
            },
        }
        for section, patch in overrides.items():
            base[section].update(patch)
        return base

    def test_marta_keller_case_is_conditional(self):
        from worker.workflows.eligibility_decision import evaluate_rules
        outcome = evaluate_rules(self._registers(), declared_income_eur=1200)
        assert outcome["decision"] == "CONDITIONAL"
        assert any("R6 childcare" in c for c in outcome["reasons"]["conditions"])
        assert any("R5 discrepancy" in p and "matches" in p for p in outcome["reasons"]["passed"])

    def test_clean_case_is_approved(self):
        from worker.workflows.eligibility_decision import evaluate_rules
        outcome = evaluate_rules(self._registers(
            child_benefit={"childcare_enrollments": "Active since 2025"},
        ), declared_income_eur=None)
        assert outcome["decision"] == "APPROVED"
        assert outcome["reasons"]["failures"] == []
        assert outcome["reasons"]["conditions"] == []

    def test_high_income_is_declined(self):
        from worker.workflows.eligibility_decision import evaluate_rules
        outcome = evaluate_rules(self._registers(
            payroll={"income_net_monthly": "EUR 4,000"},
        ), declared_income_eur=None)
        assert outcome["decision"] == "DECLINED"
        assert any("R3 income" in f for f in outcome["reasons"]["failures"])

    def test_reduced_band_is_conditional(self):
        from worker.workflows.eligibility_decision import evaluate_rules
        outcome = evaluate_rules(self._registers(
            payroll={"income_net_monthly": "EUR 2,900"},
            child_benefit={"childcare_enrollments": "Active since 2025"},
        ), declared_income_eur=None)
        assert outcome["decision"] == "CONDITIONAL"
        assert any("reduced subsidy" in c for c in outcome["reasons"]["conditions"])

    def test_income_discrepancy_flags_officer_review(self):
        from worker.workflows.eligibility_decision import evaluate_rules
        outcome = evaluate_rules(self._registers(
            child_benefit={"childcare_enrollments": "Active since 2025"},
        ), declared_income_eur=3000)
        assert outcome["decision"] == "CONDITIONAL"
        assert any("R5 discrepancy" in c and "officer review" in c
                   for c in outcome["reasons"]["conditions"])

    def test_missing_residency_fails(self):
        from worker.workflows.eligibility_decision import evaluate_rules
        outcome = evaluate_rules(self._registers(
            residency={"residency_status": ""},
        ), declared_income_eur=None)
        assert outcome["decision"] == "DECLINED"
        assert any("R1 residency" in f for f in outcome["reasons"]["failures"])

    def test_income_parser_handles_eur_format(self):
        from worker.workflows.eligibility_decision import _parse_income
        assert _parse_income("EUR 1,150") == 1150
        assert _parse_income("") is None
        assert _parse_income("none") is None


# --- Cross-border OOTS evidence broker (Beat 5b) -------------------------------

OOTS_OK_CONFIG = {
    "version": "test",
    "connected_countries": [{"code": "ALM", "name": "Republic of Almeria"}],
    "evidence_types": {
        "employment-history": {
            "description": "Verified employment history",
            "issuing_register": "Almeria Social Security Employment Register",
            "purpose_tag": "childcare-subsidy-application",
            "fields": ["employer_name", "employment_period", "gross_annual_eur"],
        },
    },
}


def _oots_audit(tmp_path, monkeypatch):
    """Point the audit trail at a temp file and return it for assertions."""
    log_path = tmp_path / "audit-oots.jsonl"
    monkeypatch.setenv("ONCE_ONLY_AUDIT_PATH", str(log_path))
    return log_path


def test_oots_ok_returns_only_catalogued_fields(tmp_path, monkeypatch):
    _oots_audit(tmp_path, monkeypatch)
    payload = tools_core.request_cross_border_evidence(
        "NSIA-CS-2026-0512", "employment-history", "ALM",
        "pre-2024 employment verification", "NSIA-CONS-2026-0512-OOTS",
        oots_config=OOTS_OK_CONFIG,
    )
    assert payload["status"] == "ok"
    assert payload["evidence_id"] == "OOTS-ALM-EH-2026-004217"
    assert payload["fields_returned"] == ["employer_name", "employment_period", "gross_annual_eur"]
    assert set(payload["values"]) == set(payload["fields_returned"])
    assert payload["country"]["code"] == "ALM"
    assert "no access to the issuing register" in payload["note"]


def test_oots_unconnected_country_refused(tmp_path, monkeypatch):
    _oots_audit(tmp_path, monkeypatch)
    payload = tools_core.request_cross_border_evidence(
        "NSIA-CS-2026-0512", "employment-history", "XYZ",
        "why not", "NSIA-CONS-2026-0512-OOTS", oots_config=OOTS_OK_CONFIG,
    )
    assert payload["status"] == "denied"
    assert payload["clause"] == "oots-country-not-connected"


def test_oots_out_of_catalogue_evidence_refused(tmp_path, monkeypatch):
    _oots_audit(tmp_path, monkeypatch)
    # tax records are a denied domain at home AND absent from the catalogue
    payload = tools_core.request_cross_border_evidence(
        "NSIA-CS-2026-0512", "full-tax-file", "ALM",
        "officer asks for everything", "NSIA-CONS-2026-0512-OOTS",
        oots_config=OOTS_OK_CONFIG,
    )
    assert payload["status"] == "denied"
    assert payload["clause"] == "oots-evidence-not-in-catalogue"


def test_oots_missing_consent_refused(tmp_path, monkeypatch):
    _oots_audit(tmp_path, monkeypatch)
    payload = tools_core.request_cross_border_evidence(
        "NSIA-CS-2026-0512", "employment-history", "ALM",
        "no consent on file", consent_reference=None, oots_config=OOTS_OK_CONFIG,
    )
    assert payload["status"] == "denied"
    assert payload["clause"] == "oots-consent-required"


def test_oots_denials_and_allows_are_audited(tmp_path, monkeypatch):
    log_path = _oots_audit(tmp_path, monkeypatch)
    tools_core.request_cross_border_evidence(
        "NSIA-CS-2026-0512", "employment-history", "XYZ", "x", "consent",
        oots_config=OOTS_OK_CONFIG,
    )
    tools_core.request_cross_border_evidence(
        "NSIA-CS-2026-0512", "employment-history", "ALM", "y", "NSIA-CONS-2026-0512-OOTS",
        oots_config=OOTS_OK_CONFIG,
    )
    events = [json.loads(line) for line in log_path.read_text().splitlines() if line.strip()]
    oots_events = [e for e in events if e.get("action") == "tool.request_cross_border_evidence"]
    assert [e["outcome"] for e in oots_events] == ["denied", "ok"]
    assert oots_events[1]["evidence_id"] == "OOTS-ALM-EH-2026-004217"


def test_oots_tool_is_registered_in_agent_schemas():
    from once_only.agent import TOOL_SCHEMAS
    names = {t["function"]["name"] for t in TOOL_SCHEMAS}
    assert "request_cross_border_evidence" in names


def test_oots_catalogue_loads_from_registry():
    config = registry.load_oots_config()
    assert "ALM" in {c["code"] for c in config.get("connected_countries", [])}
    assert "employment-history" in config.get("evidence_types", {})
