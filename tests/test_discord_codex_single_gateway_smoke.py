from pathlib import Path

from scripts import discord_codex_single_gateway_smoke as smoke


def test_render_message_replaces_run_id() -> None:
    message = smoke._render_message("agent content {run_id}: prepare video", "SGBV1_TEST123")

    assert message == "agent content SGBV1_TEST123: prepare video"


def test_render_message_appends_run_id_when_missing() -> None:
    message = smoke._render_message("agent content prepare video", "SGBV1_TEST123")

    assert message == "agent content prepare video Run-ID: SGBV1_TEST123"


def test_changed_artifacts_detects_new_markdown_under_expected_prefix(tmp_path: Path) -> None:
    workbench = tmp_path
    prefix = "content/youtube"
    before = smoke._artifact_snapshot(workbench, [prefix])
    target = workbench / prefix / "example.md"
    target.parent.mkdir(parents=True)
    target.write_text("---\ntype: youtube-video-package\n---\n", encoding="utf-8")

    changed = smoke._changed_artifacts(workbench, [prefix], before)

    assert changed == ["content/youtube/example.md"]
    assert smoke._prefix_has_changed_artifact(prefix, changed)


def test_safe_expected_prefixes_rejects_path_escape() -> None:
    assert smoke._safe_expected_prefixes(["content/youtube", "../.env", "/tmp/x", "a/../b"]) == ["content/youtube"]


def test_text_fingerprint_does_not_store_raw_text() -> None:
    fingerprint = smoke._text_fingerprint("customer prompt with private context")

    assert fingerprint["redacted"] is True
    assert fingerprint["length"] == len("customer prompt with private context")
    assert "customer" not in str(fingerprint)
