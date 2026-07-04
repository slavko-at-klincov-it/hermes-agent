"""Tests for durable Codex CLI command construction."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


PROJECT_HOME = Path(__file__).resolve().parents[1]
HERMES_AGENT_ROOT = PROJECT_HOME / "runtime" / "hermes" / "hermes-agent"
DELEGATE = PROJECT_HOME / "overlays" / "hermes-agent" / "tools" / "codex_delegate_tool.py"

sys.path.insert(0, str(HERMES_AGENT_ROOT))


def _load_delegate():
    spec = importlib.util.spec_from_file_location("codex_delegate_tool_under_test", DELEGATE)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_new_exec_command_uses_verified_workdir_sandbox_model_and_effort(tmp_path: Path) -> None:
    mod = _load_delegate()

    command = mod.build_codex_command(
        "/opt/homebrew/bin/codex",
        args={
            "model": "gpt-5.5",
            "reasoning_effort": "xhigh",
            "sandbox": "workspace-write",
            "approval_policy": "never",
        },
        workdir=tmp_path,
        prompt="Do the task",
        mode="sandboxed",
    )

    assert command == [
        "/opt/homebrew/bin/codex",
        "--ask-for-approval",
        "never",
        "exec",
        "--cd",
        str(tmp_path),
        "--sandbox",
        "workspace-write",
        "--model",
        "gpt-5.5",
        "--config",
        'model_reasoning_effort="xhigh"',
        "Do the task",
    ]


def test_resume_command_does_not_invent_cd_or_sandbox_flags(tmp_path: Path) -> None:
    mod = _load_delegate()

    command = mod.build_codex_command(
        "/opt/homebrew/bin/codex",
        args={"resume_session_id": "019efa-session", "model": "gpt-5.4-mini", "reasoning_effort": "low"},
        workdir=tmp_path,
        prompt="Continue",
        mode="sandboxed",
    )

    assert command == [
        "/opt/homebrew/bin/codex",
        "--ask-for-approval",
        "never",
        "exec",
        "resume",
        "--model",
        "gpt-5.4-mini",
        "--config",
        'model_reasoning_effort="low"',
        "019efa-session",
        "Continue",
    ]
    assert "--cd" not in command
    assert "--sandbox" not in command
