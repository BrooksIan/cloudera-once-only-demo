# Once-Only Register Loader - Mistral workflow (code workflow)
#
# Loads the NSIA register data into Iceberg tables on HiveServer2.
# Triggered from the CML demo console (or any HTTP client):
#
#   POST /v1/workflows/once-only-register-loader/execute
#   {
#     "jdbc_url": "jdbc:hive2://hs2-...cloudera.site:443/default;transportMode=http;httpPath=cliservice;ssl=true",
#     "jwt": "<CDW token>",
#     "database": "nsia_registers"          # optional, default nsia_registers
#   }
#
# Idempotent: CREATE ... IF NOT EXISTS, and seed rows are only inserted when
# the target case_id is absent. Returns a verification summary per table.
#
# SECURITY NOTE: the CDW JWT travels in the workflow input and appears in
# execution metadata. Use a short-lived token for demos and revoke after.
#
# Workflow project dependencies (add to the scaffolded project's pyproject):
#   "impyla>=0.10", "numpy>=2.0"

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

import mistralai.workflows as workflows
from mistralai.workflows import workflow


class LoadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jdbc_url: str
    jwt: str
    database: str = "nsia_registers"


@workflow.define(name="once-only-register-loader")
class RegisterLoaderWorkflow:
    @workflow.entrypoint
    async def run(self, params: LoadInput) -> dict:
        import asyncio

        # Hard wall-clock budget: a hung HiveServer2 connect must fail fast
        # with a named error, not run forever (PROVEN 2026-11-30: an execution
        # blocked 10+ minutes on connect with no timeout).
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._load, params), timeout=300
            )
        except asyncio.TimeoutError:
            raise RuntimeError(
                "register-loader timed out after 300s - HiveServer2 connect "
                "or DDL hung (check jwt validity, network path, and "
                "ONCE_ONLY_HS2_JDBC_URL)"
            )

    # -- register DDL + seed (mirrors tools/provision_iceberg.py) ----------

    CASE = "NSIA-CS-2026-0512"          # childcare-subsidy case (Marta Keller)
    CASE_FILE = "NSIA-HS-2026-0417"     # housing-support case file

    def _load(self, params: LoadInput) -> dict:
        from impala.dbapi import connect

        db = params.database
        host_part = params.jdbc_url.split("//", 1)[1].split(";", 1)[0]
        path = params.jdbc_url.split("httpPath=")[-1].split(";")[0] if "httpPath=" in params.jdbc_url else "cliservice"
        host, _, port = host_part.partition(":")

        ddl = [
            f"CREATE DATABASE IF NOT EXISTS {db}",
            f"""CREATE TABLE IF NOT EXISTS {db}.nsia_register_residency (
  case_id STRING, address_current STRING, registered_since STRING,
  residency_status STRING, health_sanction_flag STRING, as_of_date DATE
) STORED BY ICEBERG""",
            f"""CREATE TABLE IF NOT EXISTS {db}.nsia_register_payroll (
  case_id STRING, income_net_monthly STRING, income_source STRING,
  income_stable_months STRING, banking_withdrawal_flag STRING, as_of_date DATE
) STORED BY ICEBERG""",
            f"""CREATE TABLE IF NOT EXISTS {db}.nsia_register_child_benefit (
  case_id STRING, children STRING, child_benefit_status STRING,
  childcare_enrollments STRING, as_of_date DATE
) STORED BY ICEBERG""",
            f"""CREATE TABLE IF NOT EXISTS {db}.nsia_case_file (
  case_id STRING, household_composition STRING, as_of_date DATE
) STORED BY ICEBERG""",
        ]
        seeds = [
            (f"{db}.nsia_register_residency",
             ["case_id", "address_current", "registered_since", "residency_status",
              "health_sanction_flag", "as_of_date"],
             (self.CASE, "Kalkstraat 14, Velthorst", "2019-04-12",
              "Registered, continuous", "clear", "2025-11-30")),
            (f"{db}.nsia_register_payroll",
             ["case_id", "income_net_monthly", "income_source",
              "income_stable_months", "banking_withdrawal_flag", "as_of_date"],
             (self.CASE, "EUR 1,150", "Part-time employment, Norvania logistics firm",
              "14", "none", "2026-03-03")),
            (f"{db}.nsia_register_child_benefit",
             ["case_id", "children", "child_benefit_status",
              "childcare_enrollments", "as_of_date"],
             (self.CASE, "Two children, aged 7 and 11", "Active since 2025",
              "None recorded", "2026-05-04")),
            (f"{db}.nsia_case_file",
             ["case_id", "household_composition", "as_of_date"],
             (self.CASE_FILE, "3 members: applicant plus two children, aged 7 and 11",
              "2026-03-02")),
        ]

        # Connect to `default`: the target database may not exist yet, and
        # impyla runs `USE <database>` on cursor creation - before our
        # CREATE DATABASE could execute. All statements are db-qualified.
        conn = connect(
            host=host, port=int(port or 443), database="default",
            use_http_transport=True, http_path=path, use_ssl=True,
            auth_mechanism="JWT", jwt=params.jwt, retries=3,
            timeout=60,
        )
        verification: dict[str, int] = {}
        seeded: list[str] = []
        try:
            cursor = conn.cursor()
            for statement in ddl:
                cursor.execute(statement)
            for table, columns, row in seeds:
                case_id = row[0]
                cursor.execute(f"SELECT COUNT(*) FROM {table} WHERE case_id = '{case_id}'")
                existing = cursor.fetchone()
                count = existing[0] if existing else 0
                if not count:
                    values = ", ".join(f"'{v}'" for v in row)
                    cursor.execute(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({values})")
                    seeded.append(f"{table}:{case_id}")
                cursor.execute(f"SELECT COUNT(*) FROM {table} WHERE case_id = '{case_id}'")
                existing = cursor.fetchone()
                verification[table.rsplit('.', 1)[1]] = existing[0] if existing else 0
        finally:
            conn.close()
        return {
            "status": "ok",
            "database": db,
            "seeded": seeded,
            "verification_rows": verification,
            "stale_residency_preserved": verification.get("nsia_register_residency") == 1,
        }
