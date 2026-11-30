# ###########################################################################
#
# CLOUDERA APPLIED MACHINE LEARNING PROTOTYPE (AMP)
# Once-Only Principle Demo - preflight doctor (AMP Step 2).
#
# One-pass health check with a pass/fail line each: environment variables,
# Mistral key (fingerprint + probe), library visibility, worker SDK imports,
# workflow deployment status, and the HiveServer2 JDBC/JWT when the SQL
# backend is configured.
#
# The doctor is ADVISORY and always exits 0: it reports, it does not gate.
# A non-zero exit here would fail the whole AMP install over a condition
# (e.g. an empty key prompt) that later steps surface with better context.
# Read the summary table; downstream steps fail on their own if config is
# genuinely broken. Full log: outputs/step2-doctor.log
#
# ###########################################################################

import os
import sys
import time
from pathlib import Path


def _repo_root() -> Path:
    if "__file__" in globals():
        return Path(__file__).resolve().parent.parent
    for candidate in (Path.cwd(), *Path.cwd().parents):
        if (candidate / "requirements.txt").is_file() and (candidate / "tools").is_dir():
            return candidate
    raise RuntimeError(
        "cannot locate the repo root (expected requirements.txt and tools/); "
        "run this session from inside the AMP project"
    )


ROOT = _repo_root()
LOG = ROOT / "outputs" / "step2-doctor.log"
sys.path.insert(0, str(ROOT / "tools"))


def _tee(text: str) -> None:
    print(text)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a") as handle:
            handle.write(str(text).rstrip() + "\n")
    except OSError:
        pass


RESULTS: list[tuple[str, str, str]] = []  # (check, status, detail)


def _record(check: str, ok: bool, detail: str, critical: bool) -> bool:
    status = "PASS" if ok else ("FAIL" if critical else "WARN")
    RESULTS.append((check, status, detail))
    _tee(f"  [{status}] {check}: {detail}")
    return ok


def main() -> int:
    _tee(f"=== Doctor start - {time.strftime('%Y-%m-%d %H:%M:%S')} ===")

    import key_doctor

    # 1. Environment variables and key provenance
    env_key = os.environ.get("MISTRAL_API_KEY", "")
    base = os.environ.get("MISTRAL_BASE_URL", "")
    _record(
        "environment variables",
        bool(env_key and base),
        f"MISTRAL_API_KEY={key_doctor.fingerprint(env_key)}, MISTRAL_BASE_URL={base or 'NOT SET'}",
        critical=True,
    )
    _record("key source", True, key_doctor.key_source(env_key), critical=False)

    # 2. Key accepted by the deployment
    probe = {"ok": False, "status": 0, "detail": "skipped"}
    if env_key and base:
        probe = key_doctor.probe(base, env_key)
        _record(
            "key accepted",
            probe["ok"],
            f"HTTP {probe['status']} - {probe['detail']}",
            critical=True,
        )
    else:
        _record("key accepted", False, "skipped: env vars missing", critical=True)

    # 3. Library visibility
    if probe["ok"]:
        try:
            import libraries_api as api

            count = len(api.list_libraries())
            _record("library visibility", True, f"{count} libraries visible", critical=False)
        except Exception as error:  # noqa: BLE001
            _record("library visibility", False, str(error)[:150], critical=False)
    else:
        _record("library visibility", False, "skipped: key not accepted", critical=False)

    # 4. Worker SDK imports (the AMP Step 5 / console worker depends on these)
    worker_paths = [
        ROOT / "mistral-workflow" / "apps" / "worker" / "src",
        ROOT / "mistral-workflow" / "packages" / "py" / "env" / "src",
        ROOT / "mistral-workflow" / "packages" / "py" / "utils" / "src",
    ]
    for path in worker_paths:
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    try:
        from worker.entrypoints import worker as _worker_entry  # noqa: F401

        import worker.workflows  # noqa: F401

        _record("worker SDK imports", True, "worker.entrypoints.worker + worker.workflows", critical=True)
    except Exception as error:  # noqa: BLE001
        _record(
            "worker SDK imports",
            False,
            f"{type(error).__name__}: {str(error)[:150]} - re-run the dependency install step",
            critical=True,
        )

    # 5. Workflow deployment status (informational)
    try:
        import workflow_registrar

        status = workflow_registrar.registration_status()
        _record(
            "workflow deployment",
            status["state"] == "active",
            f"{workflow_registrar.deployment_name()}: {status['state']} - {status['detail']}",
            critical=False,
        )
    except Exception as error:  # noqa: BLE001
        _record("workflow deployment", False, str(error)[:150], critical=False)

    # 6. HiveServer2 (SQL backend) - warning only
    jdbc = os.environ.get("ONCE_ONLY_HS2_JDBC_URL", "")
    jwt = (os.environ.get("ONCE_ONLY_HS2_JWT") or os.environ.get("ONCE_ONLY_HS2_PASSWORD") or "").strip()
    if jdbc and jwt:
        try:
            from impala.dbapi import connect

            conn = connect(
                url=jdbc,
                auth_mechanism="NOSASL",
                jwt=jwt,
                timeout=20,
            )
            conn.close()
            _record("HiveServer2 (SQL backend)", True, "JWT connect succeeded", critical=False)
        except Exception as error:  # noqa: BLE001
            _record(
                "HiveServer2 (SQL backend)",
                False,
                f"connect failed: {str(error)[:150]} - check ONCE_ONLY_HS2_JWT (short-lived token)",
                critical=False,
            )
    else:
        _record(
            "HiveServer2 (SQL backend)",
            True,
            "not configured (ONCE_ONLY_HS2_JDBC_URL / ONCE_ONLY_HS2_JWT unset) - library backend only",
            critical=False,
        )

    # Summary
    _tee("")
    _tee(f"{'CHECK':<32}{'RESULT':<8}DETAIL")
    for check, status, detail in RESULTS:
        _tee(f"{check:<32}{status:<8}{detail}")
    failed_critical = [r for r in RESULTS if r[1] == "FAIL"]
    if failed_critical:
        _tee(f"\nDOCTOR: {len(failed_critical)} critical failure(s) - fix before running the demo (advisory only; install continues).")
        return 0
    warnings = [r for r in RESULTS if r[1] == "WARN"]
    _tee(f"\nDOCTOR: all critical checks passed ({len(warnings)} warning(s)).")
    return 0


_code = main()
if _code == 0:
    pass  # never sys.exit under the IPython kernel: SystemExit(0) is reported as a failed step
elif "__file__" in globals():
    sys.exit(_code)
else:
    raise RuntimeError("Doctor found critical failures - see log above and outputs/step2-doctor.log")
