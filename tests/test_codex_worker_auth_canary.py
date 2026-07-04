"""Tests for the no-secret Codex worker auth canary."""

from __future__ import annotations

import json
from pathlib import Path

from scripts import codex_worker_auth_canary as mod


class _FakeReport:
    def as_dict(self):
        return {
            "status": "PASS",
            "checks": [
                {"name": "codex.auth", "status": "PASS", "message": "marker returned"},
                {"name": "model", "status": "PASS", "message": "not part of canary"},
                {"name": "gateway.bridge_timeout", "status": "PASS", "message": "180"},
            ],
            "next_actions": [],
        }


def test_build_status_payload_keeps_only_canary_checks():
    payload = mod.build_status_payload(_FakeReport(), checked_at="2026-06-22T10:00:00Z")

    assert payload["status"] == "PASS"
    assert set(payload["checks"]) == {"codex.auth", "gateway.bridge_timeout"}
    assert payload["secret_policy"] == {
        "auth_files_read": False,
        "env_files_read": False,
        "auth_file_contents_printed": False,
    }


def test_write_status_uses_private_json_file(tmp_path):
    path = tmp_path / "state" / "canary.json"
    payload = {"status": "PASS", "checks": {}, "next_actions": []}

    mod.write_status(path, payload)

    assert json.loads(path.read_text(encoding="utf-8")) == payload
    assert oct(path.stat().st_mode & 0o777) == "0o600"
