"""once-only-eligibility workflow: deterministic application decision.

Reads the NSIA registers for a case, applies fixed eligibility rules
(never an LLM), writes the determination to nsia_register_decisions
(append-only decision log) and returns the outcome with per-rule reasons.

The blocking HiveServer2 work runs as a Temporal ACTIVITY (module-level
function decorated with @workflows.activity) - workflow bodies run on a
deterministic event loop that forbids threads, so asyncio.to_thread in a
workflow body raises NotImplementedError (PROVEN 2026-12-01).

Proven patterns baked in (2026-12-01):
- impyla JWT auth requires auth_mechanism="JWT" (NOSASL + jwt raises)
- connect to database="default": impyla runs USE <db> on cursor creation
- Hive syntax: STORED BY ICEBERG (not STORED AS ICEBERG)
- hard timeouts: 60s socket, 300s activity start_to_close
"""

from __future__ import annotations

import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict

import mistralai.workflows as workflows
from mistralai.workflows import activity, workflow


class DecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # CDW connection travels in the input (short-lived JWT preferred), same
    # contract as once-only-register-loader.
    jdbc_url: str
    jwt: str
    case_id: str
    database: str = "nsia_registers"
    # income the citizen declared in the application form (EUR/month);
    # compared against the payroll register and flagged on discrepancy
    declared_income_eur: Optional[int] = None
    requested_by: str = "citizen-application"


RULE_VERSION = "2026.12-v1"

# Deterministic thresholds - visible, versioned, reproducible. An LLM never
# computes the decision; the agent only narrates this output.
INCOME_LIMIT_EUR = 2500          # full subsidy ceiling
INCOME_REDUCED_EUR = 3200        # reduced-subsidy ceiling
MIN_STABLE_MONTHS = 6
INCOME_DISCREPANCY_EUR = 200     # declared vs register tolerance


def _parse_income(raw: str) -> Optional[int]:
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    return int(digits) if digits else None


def evaluate_rules(registers: dict, declared_income_eur: Optional[int]) -> dict:
    """Pure rule engine: register rows in, decision + reasons out.

    Kept free of I/O so it is unit-testable without HiveServer2.
    """
    residency = registers.get("residency") or {}
    payroll = registers.get("payroll") or {}
    child = registers.get("child_benefit") or {}

    passed: list[str] = []
    conditions: list[str] = []
    failures: list[str] = []

    status = (residency.get("residency_status") or "").strip()
    if status.lower().startswith("registered"):
        passed.append(
            f"R1 residency: '{status}' - applicant is continuously registered"
        )
    else:
        failures.append(
            f"R1 residency: '{status or 'no record'}' - continuous registration required"
        )

    sanction = (residency.get("health_sanction_flag") or "").strip().lower()
    if sanction == "clear":
        passed.append("R2 health: sanction flag 'clear'")
    else:
        failures.append(f"R2 health: sanction flag '{sanction or 'no record'}' is not clear")

    register_income = _parse_income(payroll.get("income_net_monthly") or "")
    if register_income is None:
        failures.append("R3 income: no payroll income record found")
    elif register_income <= INCOME_LIMIT_EUR:
        passed.append(
            f"R3 income: EUR {register_income}/month (register) is within the "
            f"EUR {INCOME_LIMIT_EUR} full-subsidy ceiling"
        )
    elif register_income <= INCOME_REDUCED_EUR:
        conditions.append(
            f"R3 income: EUR {register_income}/month (register) qualifies for the "
            f"reduced subsidy (EUR {INCOME_LIMIT_EUR}-{INCOME_REDUCED_EUR} band)"
        )
    else:
        failures.append(
            f"R3 income: EUR {register_income}/month (register) exceeds the "
            f"EUR {INCOME_REDUCED_EUR} ceiling"
        )

    months = _parse_income(payroll.get("income_stable_months") or "")
    if months is not None and months >= MIN_STABLE_MONTHS:
        passed.append(f"R4 stability: {months} months of stable income (>= {MIN_STABLE_MONTHS})")
    else:
        conditions.append(
            f"R4 stability: {months if months is not None else 'no'} months of stable "
            f"income - below the {MIN_STABLE_MONTHS}-month minimum, officer review advised"
        )

    if declared_income_eur is not None and register_income is not None:
        delta = abs(declared_income_eur - register_income)
        if delta > INCOME_DISCREPANCY_EUR:
            conditions.append(
                f"R5 discrepancy: declared EUR {declared_income_eur}/month vs register "
                f"EUR {register_income}/month (delta EUR {delta}) - flagged for officer review"
            )
        else:
            passed.append(
                f"R5 discrepancy: declared EUR {declared_income_eur} matches register "
                f"EUR {register_income} within EUR {INCOME_DISCREPANCY_EUR}"
            )

    enrollments = (child.get("childcare_enrollments") or "").strip()
    if not (child.get("children") or "").strip():
        failures.append("R6 household: no children recorded in the child-benefit register")
    elif enrollments.lower() in ("", "none recorded"):
        conditions.append(
            "R6 childcare: no childcare enrollment on record - enrollment to be "
            "arranged before first payment"
        )
    else:
        passed.append(f"R6 childcare: '{enrollments}'")

    if failures:
        decision = "DECLINED"
    elif conditions:
        decision = "CONDITIONAL"
    else:
        decision = "APPROVED"

    return {
        "decision": decision,
        "reasons": {"passed": passed, "conditions": conditions, "failures": failures},
        "facts": {
            "register_income_eur": register_income,
            "declared_income_eur": declared_income_eur,
            "residency_status": status,
            "children": child.get("children"),
        },
        "rule_version": RULE_VERSION,
    }


def _decide_blocking(
    jdbc_url: str,
    jwt: str,
    case_id: str,
    database: str,
    declared_income_eur: Optional[int],
    requested_by: str,
) -> dict:
    """Blocking HiveServer2 work; runs on a worker thread via to_thread."""
    from impala.dbapi import connect

    db = database
    # Hive escapes single quotes with a backslash (not ANSI '') - used in the
    # SELECT filters below; the INSERT path goes through hive_str().
    case_id = str(case_id).replace("\\", "\\\\").replace("'", "\\'")
    host_part = jdbc_url.split("//", 1)[1].split(";", 1)[0]
    path = jdbc_url.split("httpPath=")[-1].split(";")[0] if "httpPath=" in jdbc_url else "cliservice"
    host, _, port = host_part.partition(":")

    conn = connect(
        host=host, port=int(port or 443), database="default",
        use_http_transport=True, http_path=path, use_ssl=True,
        auth_mechanism="JWT", jwt=jwt, retries=3,
        timeout=60,
    )
    try:
        cursor = conn.cursor()
        cursor.execute(f"CREATE TABLE IF NOT EXISTS {db}.nsia_register_decisions (\n"
                       "  case_id STRING, decision STRING, rule_version STRING,\n"
                       "  declared_income_eur STRING, register_income_eur STRING,\n"
                       "  reasons STRING, requested_by STRING, decided_at STRING\n"
                       ") STORED BY ICEBERG")

        def one(query: str) -> dict:
            cursor.execute(query)
            row = cursor.fetchone()
            if not row:
                return {}
            # Hive qualifies SELECT * columns ("table.col") - strip the prefix
            cols = [d[0].rsplit(".", 1)[-1] for d in cursor.description]
            return dict(zip(cols, row))

        registers = {
            "residency": one(
                f"SELECT * FROM {db}.nsia_register_residency "
                f"WHERE case_id = '{case_id}' ORDER BY as_of_date DESC LIMIT 1"),
            "payroll": one(
                f"SELECT * FROM {db}.nsia_register_payroll "
                f"WHERE case_id = '{case_id}' ORDER BY as_of_date DESC LIMIT 1"),
            "child_benefit": one(
                f"SELECT * FROM {db}.nsia_register_child_benefit "
                f"WHERE case_id = '{case_id}' ORDER BY as_of_date DESC LIMIT 1"),
        }

        outcome = evaluate_rules(registers, declared_income_eur)
        if not any([*outcome["reasons"].values()]):
            raise RuntimeError(f"case '{case_id}' not found in any register")

        import json
        from datetime import datetime, timezone

        reasons_json = json.dumps(outcome["reasons"])
        decided_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        facts = outcome["facts"]

        def hive_str(value: str) -> str:
            # Hive escapes single quotes with a backslash, not ANSI ''
            return str(value).replace("\\", "\\\\").replace("'", "\\'")

        cursor.execute(
            f"INSERT INTO {db}.nsia_register_decisions "
            "(case_id, decision, rule_version, declared_income_eur, "
            " register_income_eur, reasons, requested_by, decided_at) VALUES ("
            f"'{hive_str(case_id)}', '{outcome['decision']}', '{RULE_VERSION}', "
            f"'{declared_income_eur if declared_income_eur is not None else ''}', "
            f"'{facts['register_income_eur'] if facts['register_income_eur'] is not None else ''}', "
            f"'{hive_str(reasons_json)}', "
            f"'{hive_str(requested_by)}', '{decided_at}')"
        )

        return {
            "status": "ok",
            "case_id": case_id,
            "decision": outcome["decision"],
            "reasons": outcome["reasons"],
            "facts": facts,
            "rule_version": RULE_VERSION,
            "decided_at": decided_at,
            "decision_log": f"{db}.nsia_register_decisions",
        }
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                # impyla close can raise (NoneType http transport after a
                # mid-session failure) - cleanup must never mask the real
                # error from the try block
                pass


@activity(
    start_to_close_timeout=datetime.timedelta(seconds=300),
    # A few attempts: in a mixed worker fleet a stale platform k8s worker
    # (rebuilds lag a new registration) fails the activity with
    # "not registered on this worker"; a retry can land on a fresh worker.
    # The decision INSERT only executes on success, so a retried attempt
    # cannot duplicate rows (failures happen before any write).
    retry_policy_max_attempts=3,
)
async def decide_application_activity(
    jdbc_url: str,
    jwt: str,
    case_id: str,
    database: str = "nsia_registers",
    declared_income_eur: Optional[int] = None,
    requested_by: str = "citizen-application",
) -> dict:
    # to_thread is allowed here (activities run on the worker's real event
    # loop) - the deterministic-sandbox thread ban only applies to workflow
    # bodies, which is what bit us before.
    import asyncio

    return await asyncio.to_thread(
        _decide_blocking,
        jdbc_url, jwt, case_id, database, declared_income_eur, requested_by,
    )


@workflow.define(name="once-only-eligibility")
class EligibilityDecisionWorkflow:
    @workflow.entrypoint
    async def run(self, params: DecisionInput) -> dict:
        return await decide_application_activity(
            jdbc_url=params.jdbc_url,
            jwt=params.jwt,
            case_id=params.case_id,
            database=params.database,
            declared_income_eur=params.declared_income_eur,
            requested_by=params.requested_by,
        )
