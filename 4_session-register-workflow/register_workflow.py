# ###########################################################################
#
# CLOUDERA APPLIED MACHINE LEARNING PROTOTYPE (AMP)
# Once-Only Principle Demo - register the Mistral workflow (AMP Step 3).
#
# Runs under plain Python or an IPython kernel. Blocks until the
# once-only-register-loader workflow is registered on the Mistral
# platform, then prints the final deployment state.
#
# Mechanism: starts the worker SDK entrypoint (worker.entrypoints.worker)
# inside this container. The worker self-registers every workflow spec it
# carries when it connects to the platform's Temporal queue. No CLI and
# no archive upload - both are unsupported on the Cloudera deployment.
#
# The worker process stays alive for the life of the container: it is the
# thing that executes workflow runs. The demo console's auto-registrar
# re-starts it if a later session has no worker.
#
# All output is tee'd to outputs/step3-register-workflow.log.
#
# ###########################################################################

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
LOG = ROOT / "outputs" / "step3-register-workflow.log"
sys.path.insert(0, str(ROOT / "tools"))


def _tee(text):
    print(text)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a") as handle:
            handle.write(str(text).rstrip() + "\n")
    except OSError:
        pass


def main() -> int:
    import os

    import workflow_registrar

    _tee(f"=== Step 3 start - {sys.executable} ({sys.version.split()[0]}) ===")

    missing = [
        name
        for name in ("MISTRAL_API_KEY", "MISTRAL_BASE_URL")
        if not os.environ.get(name)
    ]
    if missing:
        _tee(f"FATAL: missing required environment variables: {', '.join(missing)}.")
        _tee("Set them at AMP install time (project environment variables).")
        return 1

    deployment = workflow_registrar.deployment_name()
    _tee(f"Target workflow deployment: {deployment}")
    _tee(f"Workflow: {workflow_registrar.WORKFLOW_NAME}")

    status = workflow_registrar.registration_status()
    _tee(f"Current status: {status['state']} - {status['detail']}")

    if status["state"] == "unauthorized":
        _tee("FATAL: the Mistral API key was rejected (HTTP 401/403). Check MISTRAL_API_KEY.")
        return 1

    if status["state"] != "active":
        _tee("Starting worker to self-register the workflow (blocking wait, up to 3 minutes)...")
        final = workflow_registrar.wait_for_registration(timeout=180.0, start_if_needed=True)
        _tee(f"Final status: {final['state']} - {final['detail']}")
        if final["state"] not in ("active", "registered"):
            _tee("FATAL: workflow registration did not complete. See outputs/workflow_registration.log.")
            return 1
    else:
        _tee("Workflow already registered and live - nothing to do.")

    # give the worker a moment to confirm it stays up, then report
    time.sleep(2)
    confirm = workflow_registrar.registration_status()
    _tee(f"Confirmation: {confirm['state']} - {confirm['detail']}")
    if confirm["state"] == "active":
        _tee("Step 3 complete: workflow is live and executable from the demo console and the agent.")
        return 0
    if confirm["state"] == "registered":
        _tee("Step 3 complete (soft): workflow is registered; the worker will reconnect on demand.")
        return 0
    _tee("FATAL: workflow is not in a usable state. See outputs/workflow_registration.log.")
    return 1


_code = main()
if _code == 0:
    pass  # never sys.exit under the IPython kernel: SystemExit(0) is reported as a failed step
elif "__file__" in globals():
    sys.exit(_code)
else:
    raise RuntimeError("Step 3 failed - see log above and outputs/step3-register-workflow.log")
