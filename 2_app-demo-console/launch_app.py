# ###########################################################################
#
# CLOUDERA APPLIED MACHINE LEARNING PROTOTYPE (AMP)
# Once-Only Principle Demo - launch the demo console (Streamlit)
# on the CML application port.
#
# Runs under plain Python or an IPython kernel. The Streamlit console
# script is NOT invoked directly: depending on how Step 1 installed the
# packages (user site vs runtime env), the executable may not be on
# PATH and the app would never bind, surfacing as an application start
# timeout. `sys.executable -m streamlit` always resolves.
#
# ###########################################################################

import os
import subprocess
import sys
from pathlib import Path


def _repo_root() -> Path:
    if "__file__" in globals():
        return Path(__file__).resolve().parent.parent
    for candidate in (Path.cwd(), *Path.cwd().parents):
        if (candidate / "requirements.txt").is_file() and (candidate / "tools").is_dir():
            return candidate
    raise RuntimeError(
        "cannot locate the repo root (expected requirements.txt and tools/); "
        "run this application from inside the AMP project"
    )


ROOT = _repo_root()
PORT = os.environ.get("CDSW_APP_PORT", "8080")

cmd = [
    sys.executable, "-m", "streamlit", "run",
    str(ROOT / "app" / "demo_console.py"),
    "--server.port", PORT,
    "--server.address", "127.0.0.1",
    "--server.enableCORS", "false",
    "--server.enableXsrfProtection", "false",
    "--browser.gatherUsageStats", "false",
]

print(f"launching demo console on 127.0.0.1:{PORT} ...")
result = subprocess.run(cmd, cwd=str(ROOT))
sys.exit(result.returncode)
