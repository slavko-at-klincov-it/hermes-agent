from scripts import discord_codex_conversation_smoke as smoke


def test_secret_policy_declares_no_browser_secret_reads() -> None:
    payload = smoke.Report().as_dict()

    assert payload["secret_policy"]["discord_token_printed"] is False
    assert payload["secret_policy"]["env_file_contents_printed"] is False
    assert payload["secret_policy"]["cookies_read"] is False
    assert payload["secret_policy"]["keychain_read"] is False
    assert payload["secret_policy"]["browser_session_data_read"] is False


def test_send_via_user_ui_selects_safari(monkeypatch) -> None:
    calls = []

    def fake_safari(guild_id: str, channel_id: str, content: str, *, ui_delay: float) -> None:
        calls.append(("safari", guild_id, channel_id, content, ui_delay))

    monkeypatch.setattr(smoke, "send_via_safari", fake_safari)

    smoke.send_via_user_ui("safari", "1516381327212019722", "1519265058272575649", "test", ui_delay=7.0)

    assert calls == [("safari", "1516381327212019722", "1519265058272575649", "test", 7.0)]


def test_send_via_user_ui_defaults_to_discord_app(monkeypatch) -> None:
    calls = []

    def fake_discord_app(guild_id: str, channel_id: str, content: str) -> None:
        calls.append(("discord-app", guild_id, channel_id, content))

    monkeypatch.setattr(smoke, "send_via_discord_app", fake_discord_app)

    smoke.send_via_user_ui("discord-app", "1516381327212019722", "1519265058272575649", "test", ui_delay=7.0)

    assert calls == [("discord-app", "1516381327212019722", "1519265058272575649", "test")]
