# ###########################################################################
#
# CLOUDERA APPLIED MACHINE LEARNING PROTOTYPE (AMP)
# Once-Only Principle Demo - launch the demo console on the CML
# application port.
#
# Two console implementations:
#   TypeScript (default) - React SPA + Fastify BFF in 2_app-demo-console
#                          (Node.js >= 20, provisioned by Step 1)
#   Streamlit (fallback) - legacy Python console (app/demo_console.py)
#
# CONSOLE_MODE=auto (default): run the TypeScript console when its runtime
# is available, otherwise fall back to Streamlit with a logged reason.
# CONSOLE_MODE=node | streamlit: force one implementation.
#
# Set AGENT_ENDPOINT_URL (the once-only CML model endpoint) to enable the
# agent console tab; MISTRAL_API_KEY / MISTRAL_BASE_URL power the library tab.
#
# ###########################################################################

import os
import re
import shutil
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
CONSOLE_DIR = ROOT / "2_app-demo-console"
MODE = (os.environ.get("CONSOLE_MODE") or "auto").lower()


def _node_version(node: str) -> tuple[int, int] | None:
    try:
        out = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=15)
        match = re.match(r"v(\d+)\.(\d+)", out.stdout.strip())
        return (int(match.group(1)), int(match.group(2))) if match else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _find_node() -> str | None:
    """System Node.js >= 20, else the Step-1-provisioned copy in ROOT/.node."""
    candidates = [shutil.which("node"), *sorted((ROOT / ".node").glob("node-*/bin/node"), reverse=True)]
    for node in candidates:
        if node and Path(node).exists():
            version = _node_version(node)
            if version and version >= (20, 0):
                return node
    return None


def _node_env(node: str) -> dict:
    env = {**os.environ, "PORT": PORT}
    node_bin = str(Path(node).resolve().parent)
    env["PATH"] = f"{node_bin}:{env.get('PATH', '')}"
    return env


def _run_node_console() -> int:
    node = _find_node()
    if not node:
        print("node runtime not available (need Node.js >= 20; Step 1 provisions ROOT/.node when the engine lacks it)")
        return 1
    env = _node_env(node)
    dist = CONSOLE_DIR / "ui" / "dist"
    if not dist.is_dir():
        print("ui/dist missing - building...")
        build = subprocess.run(["npm", "run", "build"], cwd=CONSOLE_DIR, env=env)
        if build.returncode != 0:
            print("console build failed - run Step 1 (install_dependencies.py) to provision the TypeScript console")
            return build.returncode
    if not (CONSOLE_DIR / "node_modules").is_dir():
        print("node_modules missing - installing...")
        ci = subprocess.run(["npm", "ci"], cwd=CONSOLE_DIR, env=env)
        if ci.returncode != 0:
            print("npm ci failed - run Step 1 (install_dependencies.py) to provision the TypeScript console")
            return ci.returncode
    print(f"launching TypeScript demo console on 127.0.0.1:{PORT} (node: {node}) ...")
    return subprocess.run(
        ["./node_modules/.bin/tsx", "server/index.ts"],
        cwd=CONSOLE_DIR,
        env=env,
    ).returncode


def _run_streamlit_console() -> int:
    # streamlit may not be on PATH depending on how Step 1 installed the
    # packages, so always resolve through sys.executable -m streamlit.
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
    return subprocess.run(cmd, cwd=str(ROOT)).returncode


if MODE == "node" or (MODE == "auto" and _find_node()):
    code = _run_node_console()
    if MODE == "node":
        sys.exit(code)
    if code == 0:
        sys.exit(0)
    print("TypeScript console failed - falling back to the Streamlit console.")
elif MODE == "auto":
    print("TypeScript console runtime not found - falling back to the Streamlit console. Run Step 1 to provision Node.js.")

sys.exit(_run_streamlit_console())
