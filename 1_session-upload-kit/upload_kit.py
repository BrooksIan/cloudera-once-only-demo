"""AMP install session: verify Mistral deployment connectivity, then upload the
kit (fixtures + decks) into the demo library and wait for indexing.

Reads MISTRAL_BASE_URL / MISTRAL_API_KEY / DEMO_LIBRARY_NAME from the project
environment (set at AMP install time) or from a repo-root .env as a fallback.
Fails loudly with the missing variable named - never proceeds half-configured.
"""

import os
import sys
from pathlib import Path


def _repo_root() -> Path:
    """Locate the repo root. AMP install sessions run this script as an
    IPython cell (no __file__), so fall back to searching upward from the
    working directory for the tools package."""
    if "__file__" in globals():
        return Path(__file__).resolve().parent.parent
    for candidate in (Path.cwd(), *Path.cwd().parents):
        if (candidate / "tools" / "libraries_api.py").is_file():
            return candidate
    raise RuntimeError(
        "cannot locate the repo root (expected tools/libraries_api.py); "
        "run this session from inside the AMP project"
    )


REPO_ROOT = _repo_root()
sys.path.insert(0, str(REPO_ROOT / "tools"))

# Minimal .env fallback so the same script also runs outside CML.
if not os.environ.get("MISTRAL_API_KEY") and (REPO_ROOT / ".env").is_file():
    for line in (REPO_ROOT / ".env").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())

import libraries_api as api  # noqa: E402


def fail(message: str) -> None:
    print(f"FAIL: {message}")
    sys.exit(1)


def main() -> None:
    for var in ("MISTRAL_BASE_URL", "MISTRAL_API_KEY"):
        if not os.environ.get(var):
            fail(f"{var} is not set. Set it at AMP install time (project environment variables).")

    print(f"deployment: {api.base_url()}")
    try:
        libraries = api.list_libraries()
        print(f"connectivity OK - {len(libraries)} libraries visible")
    except Exception as error:  # noqa: BLE001
        fail(f"cannot reach the deployment: {str(error)[:200]}")

    library_name = os.environ.get("DEMO_LIBRARY_NAME") or "Once-Only Demo"
    library = api.find_library_by_name(library_name)
    if library is None:
        library = api.create_library(
            library_name,
            "Once-only principle demo: NSIA governed-agent fixtures",
        )
        print(f"created library {library_name!r} ({library['id']})")
    else:
        print(f"using library {library_name!r} ({library['id']})")

    library_id = library["id"]
    existing = {d.get("name") for d in api.list_documents(library_id)}

    files: list[Path] = []
    for folder in ("fixtures", "decks"):
        folder_path = REPO_ROOT / folder
        if folder_path.is_dir():
            files.extend(sorted(p for p in folder_path.iterdir() if p.is_file()))
    files = [p for p in files if p.name not in existing]
    if not files:
        print("kit already present in library - nothing to upload")
        return

    failures = 0
    for path in files:
        doc = api.upload_document(library_id, path.name, path.read_bytes(), api.mime_for(path))
        print(f"{path.name} -> {doc['id']}")
        final = api.wait_for_document(library_id, doc["id"], label=path.name)
        if final not in ("Completed", "Skipped"):
            failures += 1

    if failures:
        fail(f"{failures} document(s) did not finish indexing; check the library and rerun")
    print("kit upload complete")


main()
