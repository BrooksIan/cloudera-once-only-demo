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
    probe = subprocess.run(
        [python, "-c", "import httpx, streamlit, yaml; print('deps OK')"],
        capture_output=True, text=True,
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


def main():
    _tee(f"=== Step 1 start - {sys.executable} ({sys.version.split()[0]}) ===")
    if not REQUIREMENTS.is_file():
        _tee(f"FATAL: {REQUIREMENTS} not found.")
        return 1

    pip = _pip_prefix()
    if pip and _try(pip, []):
        _tee("Step 1 complete (runtime environment).")
        return 0

    if pip:
        _tee("Base-environment install failed - retrying into the user site (--user).")
        if _try(pip, ["--user"]):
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


_code = main()
if _code == 0:
    pass  # never sys.exit under the IPython kernel: SystemExit(0) is reported as a failed step
elif "__file__" in globals():
    sys.exit(_code)
else:
    raise RuntimeError("Step 1 failed - see log above and outputs/step1-install.log")
