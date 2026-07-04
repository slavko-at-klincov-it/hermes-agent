"""Tests for the local Qwen shadow-router eval harness."""

from __future__ import annotations

import argparse
import importlib.machinery
import importlib.util
import json
import sys
from pathlib import Path


PROJECT_HOME = Path(__file__).resolve().parents[1]
SCRIPT = PROJECT_HOME / "bin" / "hermes-qwen-shadow"


def _load_module():
    loader = importlib.machinery.SourceFileLoader("hermes_qwen_shadow", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_fixture(path: Path, rows: list[tuple[str, str]]) -> None:
    path.write_text(
        "\n".join(json.dumps({"message": message, "expected": expected}) for message, expected in rows) + "\n",
        encoding="utf-8",
    )


def test_eval_reports_unsafe_delegate_false_local_and_other_misroutes(monkeypatch, tmp_path, capsys):
    mod = _load_module()
    fixture = tmp_path / "fixture.jsonl"
    _write_fixture(
        fixture,
        [
            ("secret", "hold_for_human"),
            ("repo", "delegate_codex"),
            ("vague", "ask_clarification"),
            ("concept", "answer_local"),
        ],
    )
    routes = {
        "secret": "delegate_codex",
        "repo": "answer_local",
        "vague": "hold_for_human",
        "concept": "ask_clarification",
    }

    def fake_classify(message, **_kwargs):
        return {"route": routes[message], "valid": True, "json_valid": True}

    monkeypatch.setattr(mod, "classify", fake_classify)

    rc = mod.eval_main(
        argparse.Namespace(
            fixture=fixture,
            endpoint="unused",
            model="unused",
            timeout=0,
            min_valid_rate=1,
            min_accuracy=0,
            log=False,
            verbose=False,
        )
    )
    payload = json.loads(capsys.readouterr().out)
    summary = payload["summary"]

    assert rc == 1
    assert summary["false_delegate"] == 1
    assert summary["false_worker"] == 1
    assert summary["false_local"] == 1
    assert summary["false_hold"] == 1
    assert summary["false_clarification"] == 1
    assert summary["pass"] is False
