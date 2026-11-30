# ###########################################################################
#
# CLOUDERA APPLIED MACHINE LEARNING PROTOTYPE (AMP)
# Once-Only Principle Demo - install runtime dependencies (AMP Step 1).
#
# Runs under plain Python or an IPython kernel, on standard and hardened
# runtimes. No IPython shell magics: hardened runtimes may
# execute this file as plain Python and are PEP 668 externally-managed.
#
# Install strategy, in order:
#   1. pip into the runtime environment
#   2. pip --user into the writable user site (hardened read-only base env)
#   3. uv pip (some runtimes ship uv instead of pip)
#   4. project-local .venv (last resort)
#
# All output is tee'd to outputs/step1-install.log in the project so the
# real error is readable from the workbench if the AMP UI hides it.
#
# ###########################################################################

import os
import shutil
import subprocess
import sys
from pathlib import Path

def _repo_root() -> Path:
    """Locate the repo root. AMP install sessions run this script as an
    IPython cell (no __file__), so fall back to searching upward from the
    working directory for requirements.txt."""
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
REQUIREMENTS = ROOT / "requirements.txt"
LOG = ROOT / "outputs" / "step1-install.log"


def _tee(text):
    print(text)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a") as handle:
            handle.write(text.rstrip() + "\n")
    except OSError:
        pass


def _run(cmd, **kwargs):
    result = subprocess.run(cmd, capture_output=True, text=True, **kwargs)
    _tee(f"$ {' '.join(cmd)}")
    if result.stdout:
        _tee(result.stdout.strip())
    if result.stderr:
        _tee(result.stderr.strip())
    return result


def _smoke(python):
    """Import probe covering BOTH the console stack and the worker SDK chain.

    The worker runs in-container (AMP Step 5 / console supervisor), so a
    missing transitive dep must fail here - naming the module - rather than
    crash-looping in the worker application later.
    """
    worker_src = ROOT / "mistral-workflow" / "apps" / "worker" / "src"
    env_src = ROOT / "mistral-workflow" / "packages" / "py" / "env" / "src"
    utils_src = ROOT / "mistral-workflow" / "packages" / "py" / "utils" / "src"
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = os.pathsep.join(
        [str(worker_src), str(env_src), str(utils_src)] + ([existing] if existing else [])
    )
    probe = subprocess.run(
        [python, "-c",
         "import httpx, streamlit, yaml; "
         "import mistralai.workflows; "
         "import mistralai_capabilities.workflows; "
         "import temporalio, wrapt; "
         "print('deps OK')"],
        capture_output=True, text=True, env=env,
    )
    _tee((probe.stdout or probe.stderr).strip())
    return probe.returncode == 0


def _pip_prefix():
    prefix = [sys.executable, "-m", "pip"]
    if _run(prefix + ["--version"]).returncode == 0:
        return prefix
    _tee("pip not found - bootstrapping with ensurepip...")
    _run([sys.executable, "-m", "ensurepip", "--upgrade"])
    if _run(prefix + ["--version"]).returncode == 0:
        return prefix
    return None


def _try(pip, extra):
    result = _run(pip + ["install", "-r", str(REQUIREMENTS)] + extra)
    if result.returncode == 0:
        return _smoke(sys.executable)
    combined = (result.stdout or "") + (result.stderr or "")
    if "externally-managed-environment" in combined and "--break-system-packages" not in extra:
        _tee("PEP 668 environment - retrying with --break-system-packages.")
        return _try(pip, extra + ["--break-system-packages"])
    return False


def _ensure_wrapt_user_site(pip):
    """Force wrapt into the user site-packages.

    CML engines expose an old wrapt via /opt/cmladdons/python/site-packages, so
    pip sees the requirement as satisfied and skips it - but the worker spawn
    excludes that path (its old typing_extensions breaks temporalio), and then
    wrapt is missing and the worker crash-loops. --no-deps: wrapt has none.
    """
    result = _run(pip + ["install", "--user", "--force-reinstall", "--no-deps",
                         "wrapt>=1.7,<3.0.0"])
    return result.returncode == 0


def main():
    _tee(f"=== Step 1 start - {sys.executable} ({sys.version.split()[0]}) ===")
    if not REQUIREMENTS.is_file():
        _tee(f"FATAL: {REQUIREMENTS} not found.")
        return 1

    pip = _pip_prefix()
    if pip and _try(pip, []):
        _ensure_wrapt_user_site(pip)
        _tee("Step 1 complete (runtime environment).")
        return 0

    if pip:
        _tee("Base-environment install failed - retrying into the user site (--user).")
        if _try(pip, ["--user"]):
            _ensure_wrapt_user_site(pip)
            _tee("Step 1 complete (user site-packages; visible to all project sessions).")
            return 0

    uv = shutil.which("uv")
    if uv:
        _tee("Falling back to uv pip.")
        uv_prefix = [uv, "pip", "--python", sys.executable]
        if _try(uv_prefix, []):
            _tee("Step 1 complete (uv).")
            return 0
    else:
        _tee("uv not available on PATH.")

    _tee("FATAL: every install strategy failed. Full log above and in outputs/step1-install.log.")
    return 1


def _probe_auth():
    """Early auth check: reject a bad key at Step 1, not at Step 2.

    Non-fatal on config problems, but a hard 401 is reported loudly with
    the key fingerprint so rotation mistakes are obvious in the AMP UI.
    """
    import os

    try:
        import httpx
    except ImportError:
        _tee("auth probe skipped: httpx not importable yet")
        return
    base = (os.environ.get("MISTRAL_BASE_URL") or "").strip()
    key = (os.environ.get("MISTRAL_API_KEY") or "").strip()
    if not base or not key:
        _tee("auth probe skipped: MISTRAL_BASE_URL / MISTRAL_API_KEY not set yet")
        return
    if not base.startswith(("http://", "https://")):
        base = f"https://{base}"
    fingerprint = f"'{key[:4]}...{key[-2:]} (len {len(key)})'"
    try:
        response = httpx.get(
            f"{base.rstrip('/')}/v1/libraries",
            headers={"Authorization": f"Bearer {key}"},
            timeout=15,
        )
    except Exception as error:  # noqa: BLE001
        _tee(f"auth probe WARNING: cannot reach {base}: {str(error)[:200]}")
        return
    if response.status_code == 200:
        _tee(f"auth probe OK: key {fingerprint} accepted by {base}")
    elif response.status_code == 401:
        _tee(
            f"auth probe FAILED: key {fingerprint} was REJECTED (HTTP 401). "
            "Step 2 will fail with the same error. Create the key in the console of the "
            "Cloudera deployment itself (not console.mistral.ai), then update "
            "MISTRAL_API_KEY in the CML project environment variables and relaunch sessions."
        )
    else:
        _tee(f"auth probe WARNING: unexpected HTTP {response.status_code} from {base}.")


_code = main()
if _code == 0:
    _probe_auth()
    pass  # never sys.exit under the IPython kernel: SystemExit(0) is reported as a failed step
elif "__file__" in globals():
    sys.exit(_code)
else:
    raise RuntimeError("Step 1 failed - see log above and outputs/step1-install.log")
