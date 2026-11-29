"""Workflow registration for the once-only-register-loader Mistral workflow.

The workflow lives as a canonical Mistral workflow app in mistral-workflow/
(mistral.json, worker module, platform "workflows"). Executions are dispatched
to a *deployment* named <app>-<module>, i.e. once-only-register-loader-worker.
Until that deployment exists, POST /v1/workflows/once-only-register-loader/execute
returns 404.

Registration therefore has to happen once per Mistral workspace. This module
makes the AMP do it at launch:

- `registration_status()` checks the deployment over the REST API.
- `auto_register_if_needed()` (called at console startup) starts a background
  thread that bootstraps the Mistral CLI if missing, then runs
  `mistral apps deploy --from-disk --yes --json` inside mistral-workflow/.
  The CLI never reads the repo .env, so MISTRAL_API_KEY must be in the actual
  environment (it is, in CML) - and a key deploys into its own workspace.
- Status and the deploy log land in outputs/workflow_registration.log; the
  console's Environment tab surfaces both.

Set ONCE_ONLY_AUTO_REGISTER=0 to disable (e.g. when the workflow is already
registered in the target workspace and you want zero launch-time side effects).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_DIR = REPO_ROOT / "mistral-workflow"
LOG_PATH = REPO_ROOT / "outputs" / "workflow_registration.log"

WORKFLOW_NAME = "once-only-register-loader"
_DEPLOYMENT_SUFFIX = "-worker"

_state_lock = threading.Lock()
_state: dict = {"thread": None, "started_at": None, "phase": "idle"}


def deployment_name() -> str:
    return os.environ.get("ONCE_ONLY_WORKFLOW_DEPLOYMENT") or WORKFLOW_NAME + _DEPLOYMENT_SUFFIX


def registration_status() -> dict:
    """Check the Mistral deployment over REST. Never raises."""
    try:
        import httpx

        import libraries_api

        url = f"{libraries_api.base_url()}/v1/workflows/deployments/{deployment_name()}"
        response = httpx.get(url, headers=libraries_api.headers(), timeout=15)
        if response.status_code == 200:
            return {"state": "registered", "detail": "deployment exists"}
        if response.status_code == 404:
            return {"state": "not-registered", "detail": "no such deployment - execute would 404"}
        if response.status_code in (401, 403):
            return {"state": "unauthorized", "detail": f"HTTP {response.status_code} - check MISTRAL_API_KEY"}
        if response.status_code in (405, 501):
            return {"state": "unknown", "detail": f"HTTP {response.status_code} - endpoint not queryable; use the console in Mistral AI Studio"}
        return {"state": "unknown", "detail": f"HTTP {response.status_code}: {response.text[:160]}"}
    except Exception as error:  # noqa: BLE001
        return {"state": "unknown", "detail": str(error)[:160]}


def _log(line: str) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a") as handle:
        handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")


def _cli_path() -> Path | None:
    found = shutil.which("mistral")
    if found:
        return Path(found)
    default = Path.home() / ".mistral" / "bin" / "mistral"
    return default if default.is_file() else None


def _bootstrap_cli() -> Path:
    """Install the Mistral CLI (linux engines get the right binary)."""
    script = "curl -fsSL https://mistral.ai/cli/install.sh"
    if not shutil.which("curl"):
        import urllib.request

        script_body = urllib.request.urlopen("https://mistral.ai/cli/install.sh", timeout=60).read().decode()
        proc = subprocess.run(["bash", "-c", script_body], capture_output=True, text=True, timeout=300)
    else:
        proc = subprocess.run(["bash", "-c", script + " | bash"], capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError(f"CLI install failed: {(proc.stderr or proc.stdout)[-300:]}")
    cli = _cli_path()
    if cli is None:
        raise RuntimeError("CLI install reported success but no mistral binary was found")
    return cli


def _run_deploy(cli: Path) -> None:
    _log(f"deploying workflow app from {APP_DIR} (--from-disk)")
    if not os.environ.get("MISTRAL_API_KEY"):
        # The CLI never reads the repo .env; in CML the key is a real env var.
        raise RuntimeError("MISTRAL_API_KEY is not set in the environment - the CLI will refuse to deploy")
    proc = subprocess.run(
        [str(cli), "apps", "deploy", "--from-disk", "--yes", "--json"],
        cwd=str(APP_DIR), env=dict(os.environ), capture_output=True, text=True, timeout=1200,
    )
    _log(f"deploy exit {proc.returncode}")
    if proc.stdout:
        _log("stdout: " + proc.stdout[-2000:])
    if proc.stderr:
        _log("stderr: " + proc.stderr[-2000:])
    if proc.returncode != 0:
        raise RuntimeError(f"mistral apps deploy failed (exit {proc.returncode}); see the log")

    deadline = time.time() + 900
    while time.time() < deadline:
        status = registration_status()
        if status["state"] == "registered":
            _log("workflow deployment is live")
            with _state_lock:
                _state["phase"] = "registered"
            return
        time.sleep(15)
    raise RuntimeError("deployment did not register within 15 minutes; check Mistral AI Studio")


def _worker() -> None:
    try:
        with _state_lock:
            _state["phase"] = "bootstrapping-cli"
        cli = _cli_path() or _bootstrap_cli()
        with _state_lock:
            _state["phase"] = "deploying"
        _run_deploy(cli)
    except Exception as error:  # noqa: BLE001
        _log(f"FAILED: {error}")
        with _state_lock:
            _state["phase"] = "failed"
            _state["error"] = str(error)[:300]


def current_state() -> dict:
    with _state_lock:
        return dict(_state)


def auto_register_if_needed(force: bool = False) -> None:
    """Called at console startup: fire the registration thread if appropriate.

    No-op when disabled (ONCE_ONLY_AUTO_REGISTER=0), not configured, already
    running, or already registered. With force=True (console button) a failed
    or idle run restarts even if the workflow looks registered. Never raises,
    never blocks.
    """
    if not force and os.environ.get("ONCE_ONLY_AUTO_REGISTER", "1").strip().lower() in ("0", "false", "no"):
        return
    if not os.environ.get("MISTRAL_API_KEY"):
        return
    if registration_status()["state"] == "registered":
        with _state_lock:
            _state["phase"] = "registered"
        return
    with _state_lock:
        if _state["thread"] is not None and _state["thread"].is_alive():
            return
        _state["thread"] = threading.Thread(target=_worker, name="workflow-registrar", daemon=True)
        _state["started_at"] = time.time()
        _state["phase"] = "starting"
        _state["thread"].start()
