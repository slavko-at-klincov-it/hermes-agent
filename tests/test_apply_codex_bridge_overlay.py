"""Tests for the tracked Hermes runtime overlay helper."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


PROJECT_HOME = Path(__file__).resolve().parents[1]
SCRIPT = PROJECT_HOME / "scripts" / "apply_codex_bridge_overlay.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("apply_codex_bridge_overlay", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_bridge(root: Path, text: str) -> Path:
    path = root / "tools" / "codex_bridge_gateway.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_overlay_check_passes_when_runtime_matches(tmp_path):
    mod = _load_module()
    overlay = tmp_path / "overlay"
    runtime = tmp_path / "runtime"
    _write_bridge(overlay, "print('bridge')\n")
    _write_bridge(runtime, "print('bridge')\n")

    report = mod.evaluate(
        overlay_root=overlay,
        runtime_root=runtime,
        overlay_files=("tools/codex_bridge_gateway.py",),
    )

    assert report.status == "PASS"
    assert report.files[0].status == "PASS"
    assert report.files[0].source_sha256 == report.files[0].target_sha256


def test_overlay_check_revises_when_runtime_differs(tmp_path):
    mod = _load_module()
    overlay = tmp_path / "overlay"
    runtime = tmp_path / "runtime"
    _write_bridge(overlay, "print('tracked')\n")
    _write_bridge(runtime, "print('live')\n")

    report = mod.evaluate(
        overlay_root=overlay,
        runtime_root=runtime,
        overlay_files=("tools/codex_bridge_gateway.py",),
    )

    assert report.status == "REVISE"
    assert report.files[0].status == "REVISE"
    assert "differs" in report.files[0].message
    assert report.next_actions


def test_overlay_apply_copies_tracked_file_to_runtime(tmp_path):
    mod = _load_module()
    overlay = tmp_path / "overlay"
    runtime = tmp_path / "runtime"
    _write_bridge(overlay, "print('tracked')\n")
    _write_bridge(runtime, "print('old')\n")

    report = mod.evaluate(
        overlay_root=overlay,
        runtime_root=runtime,
        apply_changes=True,
        overlay_files=("tools/codex_bridge_gateway.py",),
    )

    assert report.status == "PASS"
    assert report.files[0].message == "applied tracked overlay to runtime"
    assert (runtime / "tools" / "codex_bridge_gateway.py").read_text(encoding="utf-8") == "print('tracked')\n"
