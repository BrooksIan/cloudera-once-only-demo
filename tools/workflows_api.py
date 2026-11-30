"""Minimal Mistral Workflows API client (trigger + poll).

Mirrors libraries_api.py: environment-configured, tiny surface, typed errors.

Configuration comes from the environment (load the repo .env before running):
- MISTRAL_API_KEY   app key with workflow-execute permission
- MISTRAL_BASE_URL  e.g. https://api.mistral.cloudera-applied-ai.com

Endpoints used (Mistral Workflows API):
- POST /v1/workflows/{name}/execute       start a run, returns execution_id
- GET  /v1/workflows/executions/{id}      poll run status/result
"""

from __future__ import annotations

import os
import time

import httpx


class WorkflowApiError(RuntimeError):
    """A Workflows API call failed, carrying the HTTP status and response body."""


def base_url() -> str:
    url = os.environ["MISTRAL_BASE_URL"].strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        # AMP install often drops the scheme; default to HTTPS.
        url = f"https://{url}"
    return url


def headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {os.environ['MISTRAL_API_KEY']}",
        "accept": "application/json",
    }


def _raise(response: httpx.Response, action: str) -> None:
    if response.status_code >= 400:
        raise WorkflowApiError(f"{action} failed: HTTP {response.status_code}: {response.text[:500]}")


def _client() -> httpx.Client:
    return httpx.Client(timeout=120, follow_redirects=True)


def list_workflows() -> list[dict]:
    with _client() as client:
        response = client.get(f"{base_url()}/v1/workflows", headers=headers())
        _raise(response, "list workflows")
        return response.json().get("workflows", [])


def execute_workflow(name: str, payload: dict | None = None) -> dict:
    """Start a workflow run; returns the execution descriptor with execution_id.

    The platform expects the workflow input nested under an "input" key
    (PROVEN 2026-11-30: a flat body 422s with "required property" errors,
    {"input": {...}} returns 200).
    """
    with _client() as client:
        response = client.post(
            f"{base_url()}/v1/workflows/{name}/execute",
            headers={**headers(), "content-type": "application/json"},
            json={"input": payload or {}},
        )
        _raise(response, f"execute workflow {name!r}")
        return response.json()


def get_execution(execution_id: str) -> dict:
    with _client() as client:
        response = client.get(f"{base_url()}/v1/workflows/executions/{execution_id}", headers=headers())
        _raise(response, f"get execution {execution_id!r}")
        return response.json()


def wait_for_execution(execution_id: str, timeout_s: int = 300, poll_s: int = 5) -> dict:
    """Poll until the execution reaches a terminal status; returns the final descriptor."""
    deadline = time.time() + timeout_s
    while True:
        execution = get_execution(execution_id)
        status = str(execution.get("status", "")).upper()
        if status in ("COMPLETED", "SUCCEEDED", "FAILED", "CANCELLED", "TERMINATED"):
            return execution
        if time.time() > deadline:
            return {**execution, "status": "TIMED_OUT_WAITING"}
        time.sleep(poll_s)
