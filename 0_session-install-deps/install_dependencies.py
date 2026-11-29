# ###########################################################################
#
# CLOUDERA APPLIED MACHINE LEARNING PROTOTYPE (AMP)
# Once-Only Principle Demo - install runtime dependencies (AMP Step 1).
#
# Runs under plain Python or an IPython kernel, on standard and hardened
# runtimes. No IPython shell magics: hardened Python 3.14 runtimes may
# execute this file as plain Python and are PEP 668 externally-managed.
#
# ###########################################################################

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIREMENTS = ROOT / "requirements.txt"


def _run(cmd, **kwargs):
    result = subprocess.run(cmd, capture_output=True, text=True, **kwargs)
    if result.stdout:
        print(result.stdout.strip())
    if result.stderr:
        print(result.stderr.strip())
    return result


def _find_pip():
    """Return a pip command prefix, bootstrapping pip if it is missing."""
    prefix = [sys.executable, "-m", "pip"]
    if _run(prefix + ["--version"]).returncode == 0:
        return prefix
    print("pip not found - bootstrapping with ensurepip...")
    _run([sys.executable, "-m", "ensurepip", "--upgrade"])
    if _run(prefix + ["--version"]).returncode == 0:
        return prefix
    uv = shutil.which("uv")
    if uv:
        print("ensurepip unavailable - falling back to uv pip.")
        return [uv, "pip", "--python", sys.executable]
    return None


def _install(pip, args):
    """Install args, retrying with --break-system-packages on PEP 668 envs."""
    result = _run(pip + args)
    if result.returncode == 0:
        return True
    combined = (result.stdout or "") + (result.stderr or "")
    if "externally-managed-environment" in combined:
        print("Hardened runtime: retrying with --break-system-packages (user site).")
        return _run(pip + args + ["--break-system-packages"]).returncode == 0
    return False


def main():
    if not REQUIREMENTS.is_file():
        print(f"FATAL: {REQUIREMENTS} not found.")
        return 1
    pip = _find_pip()
    if pip is None:
        print("FATAL: no pip or uv available in this runtime; cannot install dependencies.")
        return 1
    print(f"Upgrading pip ({' '.join(pip)})...")
    _run(pip + ["install", "--upgrade", "pip"])
    print(f"Installing requirements from {REQUIREMENTS} ...")
    if not _install(pip, ["install", "-r", str(REQUIREMENTS)]):
        print("FATAL: dependency installation failed - see output above.")
        return 1
    # Smoke check: the console and tools import these at runtime.
    probe = subprocess.run(
        [sys.executable, "-c", "import httpx, streamlit, yaml; print('deps OK')"],
        capture_output=True, text=True,
    )
    print(probe.stdout.strip() or probe.stderr.strip())
    if probe.returncode != 0:
        print("FATAL: installed packages failed the import smoke test.")
        return 1
    print("Step 1 complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
