# ###########################################################################
#
# CLOUDERA APPLIED MACHINE LEARNING PROTOTYPE (AMP)
# Once-Only Principle Demo - provision the Iceberg register tables.
#
# One-time (idempotent) provisioning for the Phase 2 SQL backend: creates
# the four NSIA register tables in the configured HiveServer2 database and
# seeds the synthetic Marta Keller rows so they mirror the Phase 1 fixture
# documents exactly - including the deliberately stale residency row that
# drives the demo's discrepancy beat.
#
# Run inside a CML session with the SQL backend env vars set:
#   ONCE_ONLY_HS2_JDBC_URL (jdbc:hive2://...;transportMode=http;ssl=true)
#   ONCE_ONLY_HS2_AUTH=jwt (default) + ONCE_ONLY_HS2_JWT
#
# Creating tables in the CDW database requires DDL rights for the JWT
# principal; if the platform denies them, run the DDL via Hue/Impala
# with an admin user instead - the script's SQL is printed either way.
#
# ###########################################################################

import os
import sys
from pathlib import Path

try:
    ROOT = Path(__file__).resolve().parent.parent
except NameError:
    for ROOT in (Path.cwd(), *Path.cwd().parents):
        if (ROOT / "requirements.txt").is_file() and (ROOT / "tools").is_dir():
            break
    else:
        raise RuntimeError("cannot locate the repo root; run inside the AMP project")

sys.path.insert(0, str(ROOT / "tools"))

# impyla is an optional dependency ("sql" extra) - bootstrap it the same way
# the model endpoint bootstraps its own requirements, so this runs on a bare
# session runtime.
import importlib.util  # noqa: E402

if importlib.util.find_spec("impala") is None:
    import subprocess  # noqa: E402

    deps_dir = ROOT / ".model_deps"
    deps_dir.mkdir(exist_ok=True)
    if not (deps_dir / "impala").is_dir():
        env = dict(os.environ, PIP_USER="0")
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--target", str(deps_dir), "impyla>=0.10"],
            capture_output=True, text=True, env=env,
        )
        if result.returncode != 0:
            raise RuntimeError("impyla bootstrap failed: " + (result.stderr or "")[-1000:])
    sys.path.insert(0, str(deps_dir))

from impala.dbapi import connect  # noqa: E402

DATABASE = os.environ.get("ONCE_ONLY_HS2_DATABASE", "nsia_registers")
CASE = "NSIA-CS-2026-0512"          # childcare-subsidy case (Marta Keller)
CASE_FILE = "NSIA-HS-2026-0417"     # housing-support case file

DDL = [
    f"CREATE DATABASE IF NOT EXISTS {DATABASE}",
    f"""CREATE TABLE IF NOT EXISTS {DATABASE}.nsia_register_residency (
  case_id STRING,
  address_current STRING,
  registered_since STRING,
  residency_status STRING,
  health_sanction_flag STRING,
  as_of_date DATE
) STORED BY ICEBERG""",
    f"""CREATE TABLE IF NOT EXISTS {DATABASE}.nsia_register_payroll (
  case_id STRING,
  income_net_monthly STRING,
  income_source STRING,
  income_stable_months STRING,
  banking_withdrawal_flag STRING,
  as_of_date DATE
) STORED BY ICEBERG""",
    f"""CREATE TABLE IF NOT EXISTS {DATABASE}.nsia_register_child_benefit (
  case_id STRING,
  children STRING,
  child_benefit_status STRING,
  childcare_enrollments STRING,
  as_of_date DATE
) STORED BY ICEBERG""",
    f"""CREATE TABLE IF NOT EXISTS {DATABASE}.nsia_case_file (
  case_id STRING,
  household_composition STRING,
  as_of_date DATE
) STORED BY ICEBERG""",
]

SEEDS = [
    (f"{DATABASE}.nsia_register_residency",
     ["case_id", "address_current", "registered_since", "residency_status",
      "health_sanction_flag", "as_of_date"],
     [(CASE, "Kalkstraat 14, Velthorst", "2019-04-12", "Registered, continuous",
       "clear", "2025-11-30")]),
    (f"{DATABASE}.nsia_register_payroll",
     ["case_id", "income_net_monthly", "income_source", "income_stable_months",
      "banking_withdrawal_flag", "as_of_date"],
     [(CASE, "EUR 1,150", "Part-time employment, Norvania logistics firm",
       "14", "none", "2026-03-03")]),
    (f"{DATABASE}.nsia_register_child_benefit",
     ["case_id", "children", "child_benefit_status", "childcare_enrollments", "as_of_date"],
     [(CASE, "Two children, aged 7 and 11", "Active since 2025",
       "None recorded", "2026-05-04")]),
    (f"{DATABASE}.nsia_case_file",
     ["case_id", "household_composition", "as_of_date"],
     [(CASE_FILE, "3 members: applicant plus two children, aged 7 and 11",
       "2026-03-02")]),
]


def _connect():
    auth = os.environ.get("ONCE_ONLY_HS2_AUTH", "jwt").lower()
    jdbc = os.environ.get("ONCE_ONLY_HS2_JDBC_URL", "")
    if not jdbc:
        raise RuntimeError("ONCE_ONLY_HS2_JDBC_URL is not set")
    if ";" in jdbc:
        host_part = jdbc.split("//", 1)[1].split(";", 1)[0]
        path = jdbc.split("httpPath=")[-1].split(";")[0] if "httpPath=" in jdbc else "cliservice"
    else:
        host_part, path = jdbc, "cliservice"
    host, _, port = host_part.partition(":")
    kwargs = {"host": host, "port": int(port or 443), "database": DATABASE,
              "use_http_transport": True, "http_path": path, "use_ssl": True,
              "auth_mechanism": "NOSASL", "retries": 3}
    if auth == "jwt":
        # impyla: a jwt requires auth_mechanism="JWT", not "NOSASL"
        kwargs["auth_mechanism"] = "JWT"
        kwargs["jwt"] = os.environ.get("ONCE_ONLY_HS2_JWT") or os.environ.get("ONCE_ONLY_HS2_PASSWORD", "")
    elif auth == "plain":
        kwargs["user"] = os.environ.get("ONCE_ONLY_HS2_USER", "")
        kwargs["password"] = os.environ.get("ONCE_ONLY_HS2_PASSWORD", "")
    return connect(**kwargs)


def _fetch_one(cursor, sql):
    cursor.execute(sql)
    row = cursor.fetchone()
    return row[0] if row else 0


def main() -> None:
    conn = _connect()
    created, seeded = [], []
    try:
        cursor = conn.cursor()
        for statement in DDL:
            print(f"DDL: {statement.splitlines()[0]} ...")
            cursor.execute(statement)
        for table, columns, rows in SEEDS:
            for row in rows:
                case_id = row[0]
                count = _fetch_one(cursor, f"SELECT COUNT(*) FROM {table} WHERE case_id = '{case_id}'")
                if count:
                    print(f"seed: {table} already has case {case_id} - skipping")
                    continue
                values = ", ".join(f"'{v}'" for v in row)
                cursor.execute(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({values})")
                seeded.append(f"{table}:{case_id}")
        for table, _, rows in SEEDS:
            case_id = rows[0][0]
            count = _fetch_one(cursor, f"SELECT COUNT(*) FROM {table} WHERE case_id = '{case_id}'")
            status = "OK" if count else "MISSING"
            print(f"verify: {table} case {case_id} -> {count} row(s) [{status}]")
        print("provisioning complete" + (f"; inserted: {', '.join(seeded)}" if seeded else "; nothing to insert"))
    finally:
        conn.close()


main()
