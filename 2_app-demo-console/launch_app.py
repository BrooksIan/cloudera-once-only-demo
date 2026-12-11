# ###########################################################################
#
# CLOUDERA APPLIED MACHINE LEARNING PROTOTYPE (AMP)
# Once-Only Principle Demo - launch the demo console on the CML
# application port.
#
# Two console implementations:
#   CONSOLE_MODE=streamlit (default) - legacy Python console (app/demo_console.py)
#   CONSOLE_MODE=node                - TypeScript console (2_app-demo-console:
#                                      React SPA + Fastify BFF, Node.js >= 20)
#
# Set AGENT_ENDPOINT_URL (the once-only CML model endpoint) to enable the
# agent console tab; MISTRAL_API_KEY / MISTRAL_BASE_URL power the library tab.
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

if os.environ.get("CONSOLE_MODE") == "node":
    console_dir = ROOT / "2_app-demo-console"
    dist = console_dir / "ui" / "dist"
    if not dist.is_dir():
        print("ui/dist missing - building...")
        subprocess.run(["npm", "run", "build"], cwd=console_dir, check=True)
    print(f"launching node demo console on 127.0.0.1:{PORT} ...")
    sys.exit(
        subprocess.run(
            ["./node_modules/.bin/tsx", "server/index.ts"],
            cwd=console_dir,
            env={**os.environ, "PORT": PORT},
        ).returncode
    )

# streamlit default: the executable may not be on PATH depending on how Step 0
# installed the packages, so always resolve through sys.executable -m streamlit.
cmd = [
    sys.executable, "-m", "streamlit", "run",
    str(ROOT / "app" / "demo_console.py"),
    "--server.port", PORT,
    "--server.address", "127.0.0.1",
    "--server.enableCORS", "false",
    "--server.enableXsrfProtection", "false",
    "--browser.gatherUsageStats", "false",
]

print(f"launching streamlit demo console on 127.0.0.1:{PORT} ...")
sys.exit(subprocess.run(cmd, cwd=str(ROOT)).returncode)
