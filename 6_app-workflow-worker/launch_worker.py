# ###########################################################################
#
# CLOUDERA APPLIED MACHINE LEARNING PROTOTYPE (AMP)
# Once-Only Principle Demo - dedicated workflow worker (AMP Step 5).
#
# Long-running application: keeps the worker SDK entrypoint alive in its
# own CML application session so workflow executions never depend on the
# demo console being up. Runs a supervisor loop: if the worker process
# exits for any reason, it is restarted after a short delay, forever.
#
# This is the deployment: while this process (or the console's worker)
# polls the platform queue, the workflow is executable; when none do,
# the platform reaps the deployment and execute() 404s.
#
# Output tees to outputs/worker-app.log; the worker's own stdout/stderr
# streams into outputs/worker_process.log.
#
# ###########################################################################

import os
import subprocess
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
APP_LOG = ROOT / "outputs" / "worker-app.log"
sys.path.insert(0, str(ROOT / "tools"))

WORKER_LOG = ROOT / "outputs" / "worker_process.log"


def _log(message: str) -> None:
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] {message}"
    print(line, flush=True)
    try:
        APP_LOG.parent.mkdir(parents=True, exist_ok=True)
        with APP_LOG.open("a") as handle:
            handle.write(line + "\n")
    except OSError:
        pass


def _log_tail(path: Path, lines: int = 12) -> str:
    try:
        return "\n".join(path.read_text().splitlines()[-lines:])
    except OSError:
        return "(no log yet)"


def main() -> int:
    missing = [n for n in ("MISTRAL_API_KEY", "MISTRAL_BASE_URL") if not os.environ.get(n)]
    if missing:
        _log(f"FATAL: missing environment variables: {', '.join(missing)}")
        return 1

    import workflow_registrar

    deployment = workflow_registrar.deployment_name()
    _log(f"worker application starting; deployment '{deployment}'")

    restart_delay_s = 15
    while True:
        status = workflow_registrar.registration_status()
        _log(f"pre-launch status: {status['state']} - {status['detail']}")
        try:
            process = workflow_registrar.start_worker()
        except Exception as error:  # noqa: BLE001
            _log(f"failed to spawn worker: {error}; retrying in {restart_delay_s}s")
            time.sleep(restart_delay_s)
            continue

        _log(f"worker spawned (pid {process.pid})")
        while process.poll() is None:
            time.sleep(10)
            current = workflow_registrar.registration_status()
            if current["state"] == "active" and process.poll() is None:
                continue  # healthy; keep idling

        _log(
            f"worker exited with code {process.returncode}; last worker log lines:\n"
            f"{_log_tail(WORKER_LOG)}"
        )
        _log(f"restarting worker in {restart_delay_s}s")
        time.sleep(restart_delay_s)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
