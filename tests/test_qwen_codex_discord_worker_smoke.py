import sys
from pathlib import Path


PROJECT_HOME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_HOME / "scripts"))

import qwen_codex_discord_worker_smoke as smoke  # noqa: E402


def test_agent_fallback_message_uses_agent_command_and_marker_file() -> None:
    message = smoke.build_agent_fallback_message(
        "RUN123",
        "marker.txt",
        "PAYLOAD_OK",
        agent_alias="architect",
    )

    assert message.startswith("/agent architect RUN123:")
    assert "`marker.txt`" in message
    assert "`PAYLOAD_OK`" in message
    assert "gemappten Git-Worktree" in message


def test_agent_fallback_message_sanitizes_alias_and_supports_plain_prefix() -> None:
    message = smoke.build_agent_fallback_message(
        "RUN123",
        "marker.txt",
        "PAYLOAD_OK",
        agent_alias="architect;rm",
        command_prefix="agent",
    )

    assert message.startswith("agent architectrm RUN123:")


def test_build_message_for_agent_fallback_scenario() -> None:
    message = smoke.build_message_for_scenario(
        smoke.SCENARIO_AGENT_FALLBACK,
        "RUN123",
        "marker.txt",
        "PAYLOAD_OK",
        agent_alias="reviewer",
        agent_command_prefix="/hermes-agent",
    )

    assert message.startswith("/hermes-agent reviewer RUN123:")
    assert "Discord-Agent-Fallback" in message


def test_report_secret_policy_declares_no_browser_secret_reads() -> None:
    payload = smoke.Report().as_dict()

    assert payload["secret_policy"]["token_printed"] is False
    assert payload["secret_policy"]["cookies_read"] is False
    assert payload["secret_policy"]["keychain_read"] is False
    assert payload["secret_policy"]["browser_session_data_read"] is False


def test_send_smoke_content_supports_safari(monkeypatch) -> None:
    calls = []

    class Args:
        send = "safari"
        attachment_upload_delay = 3.0
        ui_delay = 7.0

    def fake_safari(guild_id, channel_id, content, *, attachment, attachment_upload_delay, ui_delay):
        calls.append((guild_id, channel_id, content, attachment, attachment_upload_delay, ui_delay))

    monkeypatch.setattr(smoke, "send_via_safari", fake_safari)
    report = smoke.Report()

    smoke.send_smoke_content(
        Args(),
        report,
        "1516381327212019722",
        "1519265058272575649",
        "hello",
        name="discord.send",
    )

    assert calls == [("1516381327212019722", "1519265058272575649", "hello", None, 3.0, 7.0)]
    assert report.status == "PASS"
    assert report.checks[0].name == "discord.send"


def test_inspect_gateway_log_reports_agent_fallback_marker(tmp_path: Path) -> None:
    log = tmp_path / "gateway.log"
    log.write_text(
        "codex_orchestrator route=delegate_codex reason=discord_agent_fallback "
        "marker=HERMES_CODEX_ABCDEF123456_OK\n"
        "codex_orchestrator delegate_result route=delegate_codex status= "
        "expected_marker_found=True start_error=False bridge_busy_policy=reject error=\n",
        encoding="utf-8",
    )

    result = smoke.inspect_gateway_log_markers(log, 0, ["HERMES_CODEX_ABCDEF123456_OK"])

    assert result["delegate_log"] is True
    assert result["agent_fallback_log"] is True
    assert result["delegate_result_success"] is True
    assert result["delegate_start_error"] is False
    assert result["all_markers_log"] is True


def test_inspect_gateway_log_reports_delegate_start_error(tmp_path: Path) -> None:
    log = tmp_path / "gateway.log"
    log.write_text(
        "codex_orchestrator route=delegate_codex reason=discord_agent_fallback "
        "marker=HERMES_CODEX_ABCDEF123456_OK\n"
        "codex_orchestrator delegate_result route=delegate_codex status=error "
        "expected_marker_found=False start_error=True bridge_busy_policy= error=TimeoutError\n",
        encoding="utf-8",
    )

    result = smoke.inspect_gateway_log_markers(log, 0, ["HERMES_CODEX_ABCDEF123456_OK"])

    assert result["delegate_result_success"] is False
    assert result["delegate_start_error"] is True
    assert result["delegate_expected_marker_found"] is False


def test_allow_dirty_baseline_only_ignores_preflight_dirty_worktree() -> None:
    preflight = {
        "checks": [
            {"status": "BLOCKED", "name": "router.channel_workdirs.clean"},
            {"status": "REVISE", "name": "discord.toolsets"},
        ]
    }

    status, hard_failures = smoke.effective_preflight_status(
        preflight,
        {"router.channel_workdirs.clean"},
    )

    assert status == "REVISE"
    assert hard_failures == ["discord.toolsets"]


def test_allow_dirty_baseline_can_clear_only_dirty_preflight_failure() -> None:
    preflight = {
        "checks": [
            {"status": "BLOCKED", "name": "router.channel_workdirs.clean"},
        ]
    }

    status, hard_failures = smoke.effective_preflight_status(
        preflight,
        {"router.channel_workdirs.clean"},
    )

    assert status == "PASS"
    assert hard_failures == []
