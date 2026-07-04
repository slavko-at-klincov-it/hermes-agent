import argparse
import json
import subprocess
import sys
from pathlib import Path


PROJECT_HOME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_HOME / "scripts"))

import qwen_codex_discord_action_smoke as smoke  # noqa: E402


def _args(tmp_path: Path, *, skip_codex_auth_probe: bool) -> argparse.Namespace:
    return argparse.Namespace(
        hermes_home=tmp_path / "hermes",
        launch_agent=tmp_path / "gateway.plist",
        channel_id="1519265058272575649",
        skip_codex_auth_probe=skip_codex_auth_probe,
    )


def test_run_preflight_passes_skip_codex_auth_probe(monkeypatch, tmp_path: Path) -> None:
    commands: list[list[str]] = []

    def fake_run(cmd, **_kwargs):
        commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps({"status": "PASS"}), stderr="")

    monkeypatch.setattr(smoke.subprocess, "run", fake_run)

    payload = smoke._run_preflight(_args(tmp_path, skip_codex_auth_probe=True), allow_actions=False)

    assert payload["status"] == "PASS"
    assert "--skip-codex-auth-probe" in commands[0]


def test_run_preflight_omits_skip_codex_auth_probe_by_default(monkeypatch, tmp_path: Path) -> None:
    commands: list[list[str]] = []

    def fake_run(cmd, **_kwargs):
        commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps({"status": "PASS"}), stderr="")

    monkeypatch.setattr(smoke.subprocess, "run", fake_run)

    payload = smoke._run_preflight(_args(tmp_path, skip_codex_auth_probe=False), allow_actions=True)

    assert payload["status"] == "PASS"
    assert "--skip-codex-auth-probe" not in commands[0]
    assert "--allow-discord-actions" in commands[0]
