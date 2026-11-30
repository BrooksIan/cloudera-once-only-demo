"""Key doctor: find out which Mistral API key the session is using, where it
came from, and whether the deployment accepts it.

The recurring failure mode on CML is a stale key: the project environment
variable was updated, but a running session keeps the value it was booted
with, or a repo-root .env quietly supplies an old key through the fallback
path. This module makes the situation visible and tells you the exact fix.

Usage from any session cell (after adding the repo's tools/ to sys.path):

    import key_doctor
    key_doctor.diagnose()          # prints the report
    key_doctor.diagnose(quiet=True)  # returns the report dict without printing
"""

from __future__ import annotations

import os
from pathlib import Path

import httpx


def fingerprint(value: str) -> str:
    return f"{value[:4]}...{value[-2:]} (len {len(value)})" if value else "NOT SET"


def find_env_file(start: Path | None = None) -> Path | None:
    """First .env file found from start (default cwd) upward."""
    for candidate in ((start or Path.cwd()), *(start or Path.cwd()).parents):
        if (candidate / ".env").is_file():
            return candidate / ".env"
    return None


def read_env_keys(env_file: Path) -> dict[str, str]:
    keys: dict[str, str] = {}
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            name, _, value = line.partition("=")
            keys[name.strip()] = value.strip()
    return keys


def key_source(env_key: str) -> str:
    """Human-readable origin of the key value the session is using.

    If the key is in os.environ it came from the CML project/session
    environment (injected at session boot). If os.environ has no key but a
    .env file does, the .env fallback supplied it - and that file may be
    stale even though the project settings are current.
    """
    if env_key:
        return "session environment (project env vars, captured at session boot)"
    env_file = find_env_file()
    if env_file:
        value = read_env_keys(env_file).get("MISTRAL_API_KEY", "")
        if value:
            return f"repo .env fallback ({env_file})"
    return "nowhere - no key visible to this session"


def probe(base_url: str, key: str) -> dict:
    """Call GET /v1/libraries with the key; never raises."""
    if not base_url:
        return {"status": 0, "ok": False, "detail": "MISTRAL_BASE_URL not set"}
    if not base_url.startswith(("http://", "https://")):
        base_url = f"https://{base_url}"
    try:
        response = httpx.get(
            f"{base_url.rstrip('/')}/v1/libraries",
            headers={"Authorization": f"Bearer {key.strip()}"},
            timeout=15,
        )
    except Exception as error:  # noqa: BLE001
        return {"status": 0, "ok": False, "detail": f"request failed: {str(error)[:200]}"}
    ok = response.status_code == 200
    detail = "accepted" if ok else response.text[:200]
    return {"status": response.status_code, "ok": ok, "detail": detail}


def diagnose(quiet: bool = False) -> dict:
    """Full report: which key, from where, does the deployment accept it."""
    env_key = os.environ.get("MISTRAL_API_KEY", "")
    base_url = os.environ.get("MISTRAL_BASE_URL", "")
    source = key_source(env_key)
    effective_key = env_key
    if not effective_key:
        env_file = find_env_file()
        if env_file:
            effective_key = read_env_keys(env_file).get("MISTRAL_API_KEY", "")
    result = probe(base_url, effective_key) if effective_key else {
        "status": 0, "ok": False, "detail": "no key to test",
    }
    report = {
        "base_url": base_url or "NOT SET",
        "key_fingerprint": fingerprint(effective_key),
        "key_source": source,
        "probe": result,
        "fix": _fix_hint(source, result),
    }
    if not quiet:
        print(f"deployment:      {report['base_url']}")
        print(f"key fingerprint: {report['key_fingerprint']}")
        print(f"key source:      {report['key_source']}")
        print(f"probe:           HTTP {result['status']} - {result['detail']}")
        if report["fix"]:
            print(f"fix:             {report['fix']}")
    return report


def _fix_hint(source: str, result: dict) -> str:
    if result["ok"]:
        return ""
    if "no key" in source or "nowhere" in source:
        return (
            "set MISTRAL_API_KEY and MISTRAL_BASE_URL in the CML project "
            "environment variables, then stop and relaunch the session"
        )
    if result["status"] == 401 and ".env fallback" in source:
        return (
            "the key came from a repo .env file, not the project settings - "
            "update or delete the MISTRAL_API_KEY line in that .env, then "
            "re-run this diagnosis"
        )
    if result["status"] == 401:
        return (
            "this key was rejected by the deployment. Create a new key in the "
            "console of the Cloudera deployment itself (not console.mistral.ai), "
            "update MISTRAL_API_KEY in the project environment variables, then "
            "STOP and RELAUNCH the session - running sessions keep the key they "
            "were booted with"
        )
    if result["status"] == 0:
        return f"deployment unreachable: {result['detail']}"
    return f"unexpected HTTP {result['status']}; see the response body above"
