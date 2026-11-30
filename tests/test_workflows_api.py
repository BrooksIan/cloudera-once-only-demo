"""Workflows API client - contract tests, no network."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import workflows_api


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


def _set_env(monkeypatch):
    monkeypatch.setenv("MISTRAL_BASE_URL", "https://api.example.com/")
    monkeypatch.setenv("MISTRAL_API_KEY", "key-123")


def test_base_url_strips_trailing_slash(monkeypatch):
    _set_env(monkeypatch)
    assert workflows_api.base_url() == "https://api.example.com"


def test_execute_workflow_posts_to_named_route(monkeypatch):
    _set_env(monkeypatch)
    captured = {}

    def fake_post(self, url, headers=None, json=None):
        captured["url"] = url
        captured["json"] = json
        return FakeResponse(payload={"execution_id": "exec-1", "status": "RUNNING"})

    monkeypatch.setattr(workflows_api.httpx.Client, "post", fake_post)
    result = workflows_api.execute_workflow("once-only-register-loader", {"database": "nsia_registers"})
    assert result["execution_id"] == "exec-1"
    assert captured["url"] == "https://api.example.com/v1/workflows/once-only-register-loader/execute"
    assert captured["json"] == {"input": {"database": "nsia_registers"}}


def test_error_raises_workflow_api_error(monkeypatch):
    _set_env(monkeypatch)

    def fake_post(self, url, headers=None, json=None):
        return FakeResponse(status_code=404, text='{"detail": "Workflow not found"}')

    monkeypatch.setattr(workflows_api.httpx.Client, "post", fake_post)
    with pytest.raises(workflows_api.WorkflowApiError):
        workflows_api.execute_workflow("nope", {})


def test_wait_for_execution_stops_on_terminal_status(monkeypatch):
    _set_env(monkeypatch)
    statuses = iter(["RUNNING", "COMPLETED"])

    def fake_get(self, url, headers=None):
        return FakeResponse(payload={"status": next(statuses), "result": "done"})

    monkeypatch.setattr(workflows_api.httpx.Client, "get", fake_get)
    monkeypatch.setattr(workflows_api.time, "sleep", lambda s: None)
    result = workflows_api.wait_for_execution("exec-1", timeout_s=10, poll_s=0)
    assert result["status"] == "COMPLETED"
    assert result["result"] == "done"


def test_base_url_adds_missing_scheme(monkeypatch):
    _set_env(monkeypatch)
    monkeypatch.setenv("MISTRAL_BASE_URL", "api.example.com")
    assert workflows_api.base_url() == "https://api.example.com"
