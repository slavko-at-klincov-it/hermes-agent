"""Tests for the Discord Codex live-preflight safety gates."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


PROJECT_HOME = Path(__file__).resolve().parents[1]
SCRIPT = PROJECT_HOME / "scripts" / "discord_codex_live_preflight.py"


def _load_preflight():
    spec = importlib.util.spec_from_file_location("discord_codex_live_preflight_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_preflight_revises_when_qwen_is_active_model() -> None:
    mod = _load_preflight()
    report = mod.Report()

    mod._check_qwen_removed_from_live_model(
        report,
        {
            "model": {"default": "qwen3.5:4b-mlx", "provider": "custom"},
            "custom_providers": [{"name": "Local Qwen", "model": "qwen3.5:4b-mlx"}],
        },
    )

    assert report.status == "REVISE"
    assert any(check.name == "qwen.live_model" for check in report.checks)


def test_preflight_passes_when_qwen_is_not_active_model() -> None:
    mod = _load_preflight()
    report = mod.Report()

    mod._check_qwen_removed_from_live_model(
        report,
        {
            "model": {"default": "gemma4:e4b", "provider": "custom"},
            "custom_providers": [{"name": "Gemma4:e4b", "model": "gemma4:e4b"}],
        },
    )

    assert report.status == "PASS"
    assert report.checks[-1].status == "PASS"
