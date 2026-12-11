# ###########################################################################
#
# CLOUDERA APPLIED MACHINE LEARNING PROTOTYPE (AMP)
# Once-Only Principle Demo - hosted agent endpoint (CML model).
#
# Packages the governed once-only agent behind a REST-style contract that
# Cloudera Agent Studio workflows and the demo console can both drive:
#
#   POST {"action": "health"}                        -> liveness + config
#   POST {"action": "audit", "limit": 100}           -> audit tail
#   POST {"action": "reset"}                         -> clear the audit trail
#   POST {"action": "run", "message": "...",
#         "history": [...]}                          -> run the agent loop
#
# Every "run" response carries a trace_id; all audit events emitted during
# that run are stamped with the same trace_id (and forwarded to the Agent
# Ops & Metrics sink when ONCE_ONLY_OPS_URL is set). Enforcement is
# unchanged: the scope registry and typed refusals live in the tool layer.
#
# CML model deployment: target_file_path = 3_model-once-only-endpoint/endpoint.py
#                      target_function_name = api_wrapper
# ###########################################################################

import os
import sys
import uuid
from pathlib import Path


def _repo_root() -> Path:
    """CML models run this file as a real Python module (__file__ exists),
    but fall back to searching upward when executed as a notebook cell."""
    if "__file__" in globals():
        return Path(__file__).resolve().parent.parent
    for candidate in (Path.cwd(), *Path.cwd().parents):
        if (candidate / "tools" / "once_only").is_dir():
            return candidate
    raise RuntimeError("cannot locate the repo root (expected tools/once_only)")


REPO_ROOT = _repo_root()
sys.path.insert(0, str(REPO_ROOT / "tools"))


def _ensure_deps() -> None:
    """Model replicas start from a bare runtime image: the AMP install session
    installs packages into the user site, which the replica's Python does not
    include (ModuleNotFoundError: No module named 'httpx'). Install the model
    runtime requirements into a project-local directory - persistent across
    engines, unlike anything installed inside a build session - and prepend
    it to sys.path before any third-party import. The model needs only httpx
    and pyyaml; streamlit/numpy/pyarrow stay console-only."""
    import importlib.util

    deps_dir = REPO_ROOT / ".model_deps"
    missing = [name for name in ("httpx", "yaml") if importlib.util.find_spec(name) is None]
    if not missing:
        return
    if (deps_dir / "httpx").is_dir():
        sys.path.insert(0, str(deps_dir))
        return
    import subprocess

    deps_dir.mkdir(exist_ok=True)
    # Replica engines set PIP_USER=1; pip refuses to combine --user with
    # --target, so neutralize it for this install.
    env = dict(os.environ, PIP_USER="0")
    result = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--target", str(deps_dir),
         "httpx>=0.27", "pyyaml>=6.0", "numpy>=2.0"],
        capture_output=True, text=True, env=env,
    )
    if result.returncode != 0:
        raise RuntimeError(
            "model dependency bootstrap failed:\n"
            + (result.stderr or result.stdout)[-2000:]
        )
    sys.path.insert(0, str(deps_dir))


_ensure_deps()

from once_only import audit, tools_core  # noqa: E402
from once_only.agent import PROGRAM, CASE_ID, run_agent  # noqa: E402


def _build_backend():
    if os.environ.get("ONCE_ONLY_BACKEND", "library").lower() == "sql":
        return tools_core.SqlBackend()
    import libraries_api as api

    library_name = os.environ.get("DEMO_LIBRARY_NAME") or "Once-Only Demo"
    library = api.find_library_by_name(library_name)
    if library is None:
        raise RuntimeError(f"library {library_name!r} not found; run the upload session")
    return tools_core.LibraryBackend(library["id"])


def api_wrapper(request: dict) -> dict:
    """CML model entry point. `request` is the parsed JSON body."""
    body = request if isinstance(request, dict) else {}
    action = str(body.get("action", "run")).lower()

    if action == "health":
        return {
            "status": "ok",
            "program": PROGRAM,
            "case_id": CASE_ID,
            "backend": os.environ.get("ONCE_ONLY_BACKEND", "library"),
            "ops_sink": bool(os.environ.get("ONCE_ONLY_OPS_URL")),
            "registry_version": tools_core.load_registry().version,
        }

    if action == "audit":
        return {"status": "ok", "events": audit.tail(int(body.get("limit", 100)))}

    if action == "reset":
        removed = audit.reset()
        return {"status": "ok", "removed": removed}

    message = str(body.get("message") or "").strip()
    if not message:
        return {"status": "error", "reason": "missing 'message'"}

    history = body.get("history") or []
    trace_id = str(body.get("trace_id") or uuid.uuid4())
    locale = str(body.get("locale") or "en").lower()
    audit.set_trace_id(trace_id)
    try:
        backend = _build_backend()
        result = run_agent(message, backend, history=history, locale=locale)
    except Exception as error:  # noqa: BLE001 - errors are responses, not crashes
        audit.log_event({
            "actor": "endpoint", "action": "run", "case_id": CASE_ID,
            "outcome": "error", "clause": None, "sources": [],
            "fields_requested": [], "fields_returned": [],
        })
        return {"status": "error", "trace_id": trace_id, "reason": str(error)[:300]}
    finally:
        audit.set_trace_id(None)

    return {
        "status": "ok",
        "trace_id": trace_id,
        "final": result.get("final", ""),
        "tool_events": result.get("tool_events", []),
        "history": result.get("messages", []),
    }
