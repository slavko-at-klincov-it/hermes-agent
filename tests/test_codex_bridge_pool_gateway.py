"""Tests for the future multi-worker Codex Bridge Pool Gateway."""

from __future__ import annotations

import json
import urllib.error

from scripts import codex_bridge_pool_gateway as mod


class _FakeResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def read(self):
        return self._body


def test_pool_forwards_to_first_available_lane(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request.full_url, timeout, json.loads(request.data.decode("utf-8"))))
        return _FakeResponse({"status": "ok", "output": "done"})

    monkeypatch.setattr(mod.urllib.request, "urlopen", fake_urlopen)
    pool = mod.CodexBridgePool(["http://127.0.0.1:8766", "http://127.0.0.1:8767"], timeout=3.0)

    result = pool.run_foreground_task({"task_id": "abc", "args": {"task": "test"}})

    assert result["status"] == "ok"
    assert result["codex_bridge_pool"]["selected_lane"] == "http://127.0.0.1:8766"
    assert calls == [("http://127.0.0.1:8766/v1/tasks/foreground", 3.0, {"task_id": "abc", "args": {"task": "test"}})]


def test_pool_tries_next_lane_when_first_is_busy(monkeypatch):
    calls = []
    responses = [
        {"status": "error", "error": "Codex worker is busy for the shared worker CODEX_HOME."},
        {"status": "ok", "output": "done"},
    ]

    def fake_urlopen(request, timeout=None):
        calls.append(request.full_url)
        return _FakeResponse(responses.pop(0))

    monkeypatch.setattr(mod.urllib.request, "urlopen", fake_urlopen)
    pool = mod.CodexBridgePool(["http://127.0.0.1:8766", "http://127.0.0.1:8767"], timeout=3.0)

    result = pool.run_foreground_task({"task_id": "abc", "args": {"task": "test"}})

    assert result["status"] == "ok"
    assert result["codex_bridge_pool"]["selected_lane"] == "http://127.0.0.1:8767"
    assert result["codex_bridge_pool"]["lane_attempts"][0]["status"] == "busy"
    assert calls == [
        "http://127.0.0.1:8766/v1/tasks/foreground",
        "http://127.0.0.1:8767/v1/tasks/foreground",
    ]


def test_pool_rejects_when_all_lanes_are_busy(monkeypatch):
    def fake_urlopen(_request, timeout=None):
        return _FakeResponse({"status": "error", "error": "Codex worker is busy for the shared worker CODEX_HOME."})

    monkeypatch.setattr(mod.urllib.request, "urlopen", fake_urlopen)
    pool = mod.CodexBridgePool(["http://127.0.0.1:8766", "http://127.0.0.1:8767"], timeout=3.0)

    result = pool.run_foreground_task({"task_id": "abc", "args": {"task": "test"}})

    assert result["status"] == "error"
    assert "All Codex worker lanes" in result["error"]
    assert [attempt["status"] for attempt in result["codex_bridge_pool"]["lane_attempts"]] == ["busy", "busy"]
    assert "Do not run parallel tasks in one CODEX_HOME" in result["next_action"]


def test_pool_skips_unavailable_lane(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout=None):
        calls.append(request.full_url)
        if len(calls) == 1:
            raise urllib.error.URLError("down")
        return _FakeResponse({"status": "ok", "output": "done"})

    monkeypatch.setattr(mod.urllib.request, "urlopen", fake_urlopen)
    pool = mod.CodexBridgePool(["http://127.0.0.1:8766", "http://127.0.0.1:8767"], timeout=3.0)

    result = pool.run_foreground_task({"task_id": "abc", "args": {"task": "test"}})

    assert result["status"] == "ok"
    assert result["codex_bridge_pool"]["selected_lane"] == "http://127.0.0.1:8767"
    assert result["codex_bridge_pool"]["lane_attempts"][0]["status"] == "unavailable"


def test_pool_rejects_nonlocal_or_duplicate_lanes():
    assert mod._validate_lanes(["http://example.com:8766"])[1]
    assert mod._validate_lanes(["http://127.0.0.1:8766", "http://127.0.0.1:8766"])[1]
    lanes, problem = mod._validate_lanes(["http://127.0.0.1:8766", "http://localhost:8767"])
    assert lanes == ["http://127.0.0.1:8766", "http://localhost:8767"]
    assert problem == ""
