"""AMP install session: verify Mistral deployment connectivity, then upload the
kit (fixtures + decks) into the demo library and wait for indexing.

Reads MISTRAL_BASE_URL / MISTRAL_API_KEY / DEMO_LIBRARY_NAME from the project
environment (set at AMP install time) or from a repo-root .env as a fallback.
Fails loudly with the missing variable named - never proceeds half-configured.
"""

import os
import sys
import time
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
import key_doctor  # noqa: E402


def fail(message: str) -> None:
    print(f"FAIL: {message}")
    sys.exit(1)


def _fingerprint(value: str) -> str:
    return f"{value[:4]}...{value[-2:]} (len {len(value)})"


def main() -> None:
    for var in ("MISTRAL_BASE_URL", "MISTRAL_API_KEY"):
        if not os.environ.get(var):
            fail(f"{var} is not set. Set it at AMP install time (project environment variables).")

    print(f"deployment: {api.base_url()}")
    print(f"MISTRAL_API_KEY seen by this session: {_fingerprint(os.environ['MISTRAL_API_KEY'].strip())!r}")
    print(f"key source: {key_doctor.key_source(os.environ['MISTRAL_API_KEY'])}")
    key = os.environ["MISTRAL_API_KEY"]
    if key != key.strip():
        print("WARNING: MISTRAL_API_KEY has leading/trailing whitespace - stripping for the API call.")
        os.environ["MISTRAL_API_KEY"] = key.strip()
    try:
        libraries = api.list_libraries()
        print(f"connectivity OK - {len(libraries)} libraries visible")
    except Exception as error:  # noqa: BLE001
        message = str(error)[:200]
        if "HTTP 401" in message or "HTTP 403" in message:
            print("key was rejected - running key doctor before failing:")
            key_doctor.diagnose()
        fail(f"cannot reach the deployment: {message}")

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

    # Upload everything first; polling is opt-in (see below). Uploads run in
    # a small thread pool to fit the AMP's ~120s per-session budget: a cold
    # library uploads the whole kit, and serial multi-MB uploads blow it.
    # Each document gets one retry; the step stays idempotent, so a rerun
    # after a timeout only uploads what is still missing.
    from concurrent.futures import ThreadPoolExecutor

    uploaded: list[tuple[str, str]] = []
    upload_failures = 0

    def _upload_once(path: Path) -> tuple[str, str | None, str]:
        for attempt in (1, 2):
            try:
                doc = api.upload_document(library_id, path.name, path.read_bytes(), api.mime_for(path))
                return path.name, doc["id"], ""
            except Exception as error:  # noqa: BLE001
                if attempt == 2:
                    return path.name, None, str(error)[:200]
        return path.name, None, "unreachable"  # pragma: no cover

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_upload_once, files))
    for name, doc_id, error in results:
        if doc_id:
            print(f"{name} -> {doc_id}")
            uploaded.append((name, doc_id))
        else:
            upload_failures += 1
            print(f"{name} -> UPLOAD FAILED: {error}")
    if upload_failures:
        fail(f"{upload_failures} document(s) failed to upload; check the deployment and rerun")

    # The AMP installer gives each step ~120s including session startup, so we
    # do NOT wait for indexing by default: upload everything, check statuses
    # once, and exit. Indexing completes server-side and the demo reads
    # document text only on first use, minutes later. Set
    # ONCE_ONLY_WAIT_FOR_INDEX=1 (local runs) to block until indexed.
    settled = ("Completed", "Skipped")
    statuses: dict[str, str] = {}
    for name, doc_id in uploaded:
        try:
            statuses[name] = str(api.document_status(library_id, doc_id).get("processing_status") or "Unknown")
        except Exception as error:  # noqa: BLE001
            statuses[name] = f"status-check-failed ({str(error)[:80]})"

    if os.environ.get("ONCE_ONLY_WAIT_FOR_INDEX", "").lower() in ("1", "true", "yes"):
        pending = {n: d for n, d in uploaded if statuses.get(n) not in settled}
        deadline_s = 240
        poll_s = 5
        elapsed = 0
        while pending and elapsed < deadline_s:
            time.sleep(poll_s)
            elapsed += poll_s
            still_pending = {}
            for name, doc_id in pending.items():
                try:
                    status = str(api.document_status(library_id, doc_id).get("processing_status") or "")
                except Exception as error:  # noqa: BLE001
                    print(f"  {name}: status check failed ({str(error)[:120]}); will retry")
                    still_pending[name] = doc_id
                    continue
                if status in settled:
                    statuses[name] = status
                    print(f"  {name}: {status}")
                elif any(word in status.lower() for word in ("fail", "error")):
                    fail(f"{name}: indexing failed with status {status!r}; check the library")
                else:
                    still_pending[name] = doc_id
            pending = still_pending
        if pending:
            for name in pending:
                print(f"  WARNING: {name} still indexing after {elapsed}s; it will finish in the background")

    for name, status in statuses.items():
        if status not in settled:
            print(f"  {name}: {status} (indexing continues in the background)")
        else:
            print(f"  {name}: {status}")
    print("kit upload complete")


main()
