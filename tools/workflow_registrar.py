"""Automatic registration of the once-only Mistral workflow.

Strategy: the workflow is registered by running the worker SDK's own
entrypoint (``python -m worker.entrypoints.worker``) inside this
container. When the worker connects to the platform's Temporal queue it
self-registers every workflow spec it carries; the platform then exposes
the workflow as an app under the deployment name. No CLI, no archive
upload, no GitHub build - all of which are unsupported on the Cloudera
Mistral deployment.

The worker is a long-running process. It is first started by
``tools/workflow_registrar.py`` (auto-start, fire-and-forget) and can be
re-checked/started from the setup notebook via ``wait_for_registration``.

Environment:
    MISTRAL_API_KEY              required
    MISTRAL_BASE_URL             required (deployment base URL)
    WORKFLOWS_DEPLOYMENT_NAME    optional override, see DEFAULT_DEPLOYMENT
    ONCE_ONLY_AUTO_REGISTER      "0" disables auto-start (default on)
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))

import httpx  # noqa: E402

from libraries_api import base_url  # noqa: E402

WORKFLOW_NAME = "once-only-register-loader"
DEFAULT_DEPLOYMENT = "deployment-once-only-register-loader"
LOG_PATH = REPO_ROOT / "outputs" / "workflow_registration.log"
WORKER_LOG_PATH = REPO_ROOT / "outputs" / "worker_process.log"

_state_lock = threading.Lock()
_state: dict = {"phase": "idle", "error": None, "started_at": None}


def _log(message: str) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write(f"[{timestamp}] {message}\n")


def deployment_name() -> str:
    return (
        os.environ.get("WORKFLOWS_DEPLOYMENT_NAME")
        or os.environ.get("ONCE_ONLY_WORKFLOW_DEPLOYMENT")
        or DEFAULT_DEPLOYMENT
    )


def registration_status() -> dict:
    """Map the deployment HTTP status to a coarse state.

    Returns {"state": ..., "detail": ...} where state is one of
    active | registered | not-registered | unauthorized | unknown.
    "active" means the workflow is registered AND a worker is polling it.
    """
    key = os.environ.get("MISTRAL_API_KEY")
    if not key or not base_url():
        return {"state": "unconfigured", "detail": "MISTRAL_API_KEY / MISTRAL_BASE_URL missing"}
    url = f"{base_url().rstrip('/')}/v1/workflows/deployments/{deployment_name()}"
    try:
        response = httpx.get(url, headers={"Authorization": f"Bearer {key}"}, timeout=15)
    except Exception as error:  # noqa: BLE001
        return {"state": "unknown", "detail": f"request failed: {str(error)[:200]}"}
    if response.status_code == 200:
        payload = response.json()
        is_active = bool(payload.get("is_active"))
        workers = int(payload.get("active_worker_count") or 0)
        if is_active and workers > 0:
            return {
                "state": "active",
                "detail": f"deployment live with {workers} active worker(s)",
            }
        return {
            "state": "registered",
            "detail": "deployment exists but no active worker is polling it",
        }
    if response.status_code == 404:
        return {"state": "not-registered", "detail": f"deployment '{deployment_name()}' does not exist yet"}
    if response.status_code in (401, 403):
        return {"state": "unauthorized", "detail": f"HTTP {response.status_code}: check MISTRAL_API_KEY"}
    return {"state": "unknown", "detail": f"HTTP {response.status_code}: {response.text[:200]}"}


def worker_env() -> dict:
    env = os.environ.copy()
    # APPEND to the inherited PYTHONPATH rather than replacing it, but EXCLUDE
    # /opt/cmladdons/python/site-packages: CML engines put addon packages there
    # (wrapt among them), but the directory also ships an old typing_extensions
    # that shadows the user-site copy and breaks temporalio on Python 3.13
    # ("attribute '__default__' of 'typing.ParamSpec' objects is not writable").
    # wrapt is force-installed into the user site by Step 1 instead.
    inherited = os.environ.get("PYTHONPATH", "")
    skip = {"/opt/cmladdons/python/site-packages"}
    paths = [
        str(REPO_ROOT / "mistral-workflow" / "apps" / "worker" / "src"),
        str(REPO_ROOT / "mistral-workflow" / "packages" / "py" / "env" / "src"),
        str(REPO_ROOT / "mistral-workflow" / "packages" / "py" / "utils" / "src"),
    ]
    if inherited:
        paths.extend(
            p for p in inherited.split(os.pathsep)
            if p and p not in paths and os.path.realpath(p) not in skip
        )
    env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(paths))
    env["MISTRAL_API_KEY"] = os.environ.get("MISTRAL_API_KEY", "")
    env["MISTRAL_BASE_URL"] = base_url()
    env["WORKFLOWS_BASE_URL"] = base_url()
    env["WORKFLOWS_DEPLOYMENT_NAME"] = deployment_name()
    return env


def start_worker() -> subprocess.Popen:
    """Spawn the worker SDK entrypoint as a long-lived child process.

    stdout/stderr stream into outputs/worker_process.log so an exit code 1
    is diagnosable from the console instead of vanishing.
    """
    WORKER_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    worker_log = WORKER_LOG_PATH.open("a", encoding="utf-8")
    worker_log.write(f"\n===== worker start {time.strftime('%Y-%m-%d %H:%M:%S')} "
                     f"(python {sys.executable}) =====\n")
    worker_log.flush()
    return subprocess.Popen(
        [sys.executable, "-m", "worker.entrypoints.worker"],
        cwd=str(REPO_ROOT / "mistral-workflow"),
        env=worker_env(),
        stdout=worker_log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )


def _worker_log_tail(lines: int = 15) -> str:
    try:
        return "\n".join(WORKER_LOG_PATH.read_text().splitlines()[-lines:])
    except OSError:
        return "(no worker log found)"


def _worker_thread() -> None:
    with _state_lock:
        _state["phase"] = "starting"
        _state["started_at"] = time.time()
    try:
        if registration_status()["state"] == "active":
            with _state_lock:
                _state["phase"] = "registered"
            return
        _log(f"starting worker for deployment '{deployment_name()}' via worker SDK entrypoint")
        process = start_worker()
        deadline = time.time() + 120
        while time.time() < deadline:
            if process.poll() is not None:
                raise RuntimeError(
                    f"worker process exited with code {process.returncode}; "
                    f"last worker log lines:\n{_worker_log_tail()}"
                )
            status = registration_status()
            # Only "active" counts: "registered" (deployment exists, zero
            # workers polling) still 404s on execute.
            if status["state"] == "active":
                _log(f"registration succeeded: {status['detail']}")
                with _state_lock:
                    _state["phase"] = "registered"
                return
            time.sleep(5)
        current = registration_status()
        if current["state"] == "registered":
            raise RuntimeError(
                "worker started but never began polling the deployment "
                "(deployment registered, 0 active workers) - check the worker process logs"
            )
        raise RuntimeError("timed out waiting for workflow registration (worker may still be connecting)")
    except Exception as error:  # noqa: BLE001
        _log(f"registration failed: {error}")
        with _state_lock:
            _state["phase"] = "failed"
            _state["error"] = str(error)


def auto_register_if_needed(force: bool = False) -> None:
    """Start the registration thread if the workflow is not already live."""
    if os.environ.get("ONCE_ONLY_AUTO_REGISTER", "1").strip() == "0":
        return
    if not os.environ.get("MISTRAL_API_KEY") or not base_url():
        return
    with _state_lock:
        if not force and _state["phase"] in ("starting", "registered"):
            return
        if force and _state["phase"] == "starting":
            return
    if not force and registration_status()["state"] == "active":
        with _state_lock:
            _state["phase"] = "registered"
        return
    thread = threading.Thread(target=_worker_thread, name="workflow-registrar", daemon=True)
    thread.start()


def current_state() -> dict:
    with _state_lock:
        return dict(_state)


_supervisor_started = False


def start_supervisor(interval_s: float = 60.0, retry_cooldown_s: float = 300.0) -> None:
    """Start a background thread that keeps the workflow live.

    Every interval it checks registration_status(); if the deployment is
    missing or has no polling worker (and no attempt is already running),
    it starts the worker. After a failed attempt it cools down before
    retrying. Safe to call repeatedly: only the first call in the process
    starts the thread (Streamlit reruns call this on every script run).
    """
    global _supervisor_started
    with _state_lock:
        if _supervisor_started:
            return
        _supervisor_started = True

    def _loop() -> None:
        _log("supervisor started (periodic worker liveness check)")
        while True:
            try:
                status = registration_status()
                if status["state"] != "active":
                    with _state_lock:
                        phase = _state["phase"]
                    if phase not in ("starting",):
                        _log(f"supervisor: workflow not live ({status['state']}) - starting worker")
                        auto_register_if_needed(force=True)
                        # let the attempt finish before checking again
                        deadline = time.time() + 150
                        while time.time() < deadline:
                            with _state_lock:
                                phase = _state["phase"]
                            if phase != "starting":
                                break
                            time.sleep(5)
                        with _state_lock:
                            phase = _state["phase"]
                        if phase == "failed":
                            _log(f"supervisor: attempt failed, cooling down {retry_cooldown_s:.0f}s")
                            time.sleep(retry_cooldown_s)
            except Exception as error:  # noqa: BLE001
                _log(f"supervisor error: {error}")
            time.sleep(interval_s)

    threading.Thread(target=_loop, name="workflow-supervisor", daemon=True).start()


def wait_for_registration(timeout: float = 180.0, start_if_needed: bool = True) -> dict:
    """Blocking helper for notebooks: ensure the workflow is registered.

    Starts the worker if needed, then polls until the deployment is live.
    Returns the final registration_status() dict.
    """
    status = registration_status()
    if status["state"] == "active":
        return status
    if start_if_needed:
        auto_register_if_needed(force=True)
    deadline = time.time() + timeout
    last = status
    while time.time() < deadline:
        last = registration_status()
        if last["state"] in ("active", "registered"):
            return last
        time.sleep(5)
    return last
