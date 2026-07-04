import json
import os
import threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from scripts import operator_marketing_connector_live_preflight as live_preflight


def _configured_plan(
    *,
    url: str = "https://api.example.test/me",
    method: str = "GET",
    expected_status: list[int] | None = None,
) -> dict:
    payload = live_preflight.connector_live_preflight_template_payload()
    for connector_id, item in payload["connectors"].items():
        item["status"] = "configured"
        item["mode"] = "read_only"
        item["human_approval_required"] = True
        item["auth_type"] = "bearer"
        item["read_checks"] = [
            {
                "name": "identity",
                "method": method,
                "url": url,
                "expected_status": expected_status or [200],
            }
        ]
    return payload


def test_live_preflight_writes_no_secret_template_and_validates_it(tmp_path: Path) -> None:
    template = tmp_path / "marketing-live-preflight.json"

    payload = live_preflight.build_connector_live_preflight(template_path=template)

    assert payload["status"] == "BLOCKED"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "read_only_connector_live_preflight" in payload["claim_boundary"]["blocked_gates"]
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["read_only_http_attempted"] is False
    assert template.exists()
    text = template.read_text(encoding="utf-8")
    assert "sk-" not in text
    template_payload = json.loads(text)
    assert template_payload["live_mutations"]["publish"] is False
    assert all(item["read_checks"][0]["method"] == "GET" for item in template_payload["connectors"].values())
    assert any(check["name"] == "live_preflight.plan" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "live_preflight.configured" and check["status"] == "BLOCKED" for check in payload["checks"])


def test_live_preflight_default_template_is_idempotent_when_current(tmp_path: Path) -> None:
    template = tmp_path / "marketing-live-preflight.json"

    first = live_preflight.build_connector_live_preflight(template_path=template)
    second = live_preflight.build_connector_live_preflight(template_path=template)

    assert first["status"] == "BLOCKED"
    assert second["status"] == "BLOCKED"
    assert not any(check["status"] == "REVISE" for check in second["checks"])
    assert any(check["name"] == "templates.live_preflight" and check["status"] == "PASS" for check in second["checks"])


def test_live_preflight_accepts_filled_existing_template_without_overwrite(tmp_path: Path) -> None:
    template = tmp_path / "marketing-live-preflight.json"
    template.write_text(json.dumps(_configured_plan()), encoding="utf-8")

    payload = live_preflight.build_connector_live_preflight(
        preflight_plan=template,
        template_path=template,
    )

    assert payload["status"] == "BLOCKED"
    assert not any(check["status"] == "REVISE" for check in payload["checks"])
    assert any(check["name"] == "templates.live_preflight" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "live_preflight.read_checks" and check["status"] == "PASS" for check in payload["checks"])


def test_live_preflight_valid_plan_still_blocks_until_explicit_enable(tmp_path: Path) -> None:
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(_configured_plan()), encoding="utf-8")

    payload = live_preflight.build_connector_live_preflight(preflight_plan=plan)

    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["live_enabled"] is False
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["read_only_http_attempted"] is False
    assert any(check["name"] == "live_preflight.read_checks" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "live_preflight.enabled" and check["status"] == "BLOCKED" for check in payload["checks"])


def test_live_preflight_revises_mutating_method_and_secret_url(tmp_path: Path) -> None:
    plan = tmp_path / "plan.json"
    plan.write_text(
        json.dumps(_configured_plan(url="https://api.example.test/me?token=abc", method="POST")),
        encoding="utf-8",
    )

    payload = live_preflight.build_connector_live_preflight(preflight_plan=plan)

    assert payload["status"] == "REVISE"
    assert any(check["name"] == "live_preflight.read_checks" and check["status"] == "REVISE" for check in payload["checks"])


def test_live_preflight_revises_redirect_expected_status(tmp_path: Path) -> None:
    plan = tmp_path / "plan.json"
    plan.write_text(
        json.dumps(_configured_plan(expected_status=[302])),
        encoding="utf-8",
    )

    payload = live_preflight.build_connector_live_preflight(preflight_plan=plan)

    assert payload["status"] == "REVISE"
    assert any(check["name"] == "live_preflight.read_checks" and check["status"] == "REVISE" for check in payload["checks"])


def test_live_preflight_enabled_uses_private_env_and_read_only_runner(tmp_path: Path) -> None:
    plan = tmp_path / "plan.json"
    env_file = tmp_path / "marketing-connectors.env"
    preflight = _configured_plan(url="http://localhost:18888/health", method="HEAD")
    plan.write_text(json.dumps(preflight), encoding="utf-8")
    env_file.write_text(
        "\n".join(
            f"{item['token_env']}=token-{connector_id}"
            for connector_id, item in preflight["connectors"].items()
        )
        + "\n",
        encoding="utf-8",
    )
    os.chmod(env_file, 0o600)
    calls: list[dict] = []

    def fake_runner(check: dict, token: str, timeout: float) -> tuple[int, str]:
        calls.append({"check": check, "token": token, "timeout": timeout})
        return 200, ""

    payload = live_preflight.build_connector_live_preflight(
        preflight_plan=plan,
        env_file=env_file,
        expected_env_file=env_file,
        enable_live=True,
        allow_localhost=True,
        http_runner=fake_runner,
    )

    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["safe_claim"] == (
        "Read-only connector live preflight passed without mutation; no complete visible/live marketing team is proven."
    )
    assert "read_only_connector_live_preflight" not in payload["claim_boundary"]["blocked_gates"]
    assert "visible_agent_sidecars" in payload["claim_boundary"]["blocked_gates"]
    assert payload["secret_policy"]["env_files_read"] is True
    assert payload["secret_policy"]["read_only_http_attempted"] is True
    assert payload["secret_policy"]["token_printed"] is False
    assert payload["secret_policy"]["response_body_printed"] is False
    assert len(calls) == len(live_preflight.connector_readiness.REQUIRED_CONNECTORS)
    assert all(call["check"]["method"] == "HEAD" for call in calls)
    assert all(str(call["token"]).startswith("token-") for call in calls)
    assert payload["data"]["read_check_results"][0]["url"] == "http://localhost:18888/health"


def test_live_preflight_enabled_revises_off_target_runner_result(tmp_path: Path) -> None:
    plan = tmp_path / "plan.json"
    env_file = tmp_path / "marketing-connectors.env"
    preflight = _configured_plan(url="https://api.example.test/me", method="HEAD")
    plan.write_text(json.dumps(preflight), encoding="utf-8")
    env_file.write_text(
        "\n".join(
            f"{item['token_env']}=token-{connector_id}"
            for connector_id, item in preflight["connectors"].items()
        )
        + "\n",
        encoding="utf-8",
    )
    os.chmod(env_file, 0o600)

    payload = live_preflight.build_connector_live_preflight(
        preflight_plan=plan,
        env_file=env_file,
        expected_env_file=env_file,
        enable_live=True,
        http_runner=lambda _check, _token, _timeout: (200, "", "https://evil.example.test/me"),
    )

    assert payload["status"] == "REVISE"
    assert payload["secret_policy"]["read_only_http_attempted"] is True
    assert any(
        result.get("target_error")
        for result in payload["data"]["read_check_results"]
    )


def test_live_preflight_does_not_follow_redirects(tmp_path: Path) -> None:
    class RedirectHandler(BaseHTTPRequestHandler):
        def do_HEAD(self) -> None:
            host, port = self.server.server_address[:2]
            self.send_response(302)
            self.send_header("Location", f"http://{host}:{port}/ok")
            self.end_headers()

        def log_message(self, _format: str, *_args: object) -> None:
            return None

    server = ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[:2]
        plan = tmp_path / "plan.json"
        env_file = tmp_path / "marketing-connectors.env"
        preflight = _configured_plan(url=f"http://{host}:{port}/redirect", method="HEAD")
        plan.write_text(json.dumps(preflight), encoding="utf-8")
        env_file.write_text(
            "\n".join(
                f"{item['token_env']}=token-{connector_id}"
                for connector_id, item in preflight["connectors"].items()
            )
            + "\n",
            encoding="utf-8",
        )
        os.chmod(env_file, 0o600)

        payload = live_preflight.build_connector_live_preflight(
            preflight_plan=plan,
            env_file=env_file,
            expected_env_file=env_file,
            enable_live=True,
            allow_localhost=True,
            timeout=2.0,
        )
    finally:
        server.shutdown()
        server.server_close()

    assert payload["status"] == "REVISE"
    assert payload["secret_policy"]["read_only_http_attempted"] is True
    assert any(result["status_code"] == 302 for result in payload["data"]["read_check_results"])
    assert any(result.get("redirect_error") for result in payload["data"]["read_check_results"])


def test_live_preflight_enabled_revises_world_readable_env_without_http(tmp_path: Path) -> None:
    plan = tmp_path / "plan.json"
    env_file = tmp_path / "marketing-connectors.env"
    plan.write_text(json.dumps(_configured_plan()), encoding="utf-8")
    env_file.write_text("HERMES_MARKETING_LINKEDIN_READ_TOKEN=token\n", encoding="utf-8")
    os.chmod(env_file, 0o644)

    payload = live_preflight.build_connector_live_preflight(
        preflight_plan=plan,
        env_file=env_file,
        expected_env_file=env_file,
        enable_live=True,
        http_runner=lambda _check, _token, _timeout: (_ for _ in ()).throw(AssertionError("must not call http")),
    )

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["read_only_http_attempted"] is False
    assert any(check["name"] == "live_preflight.env_file_mode" for check in payload["checks"])


def test_live_preflight_enabled_revises_env_symlinked_parent_without_read_or_http(tmp_path: Path) -> None:
    plan = tmp_path / "plan.json"
    preflight = _configured_plan(url="http://localhost:18888/health", method="HEAD")
    plan.write_text(json.dumps(preflight), encoding="utf-8")
    external_env_dir = tmp_path / "external-connector-env"
    external_env_dir.mkdir()
    env_parent = tmp_path / "secrets" / "hermes"
    env_parent.parent.mkdir()
    env_parent.symlink_to(external_env_dir, target_is_directory=True)
    env_file = env_parent / "marketing-connectors.env"
    (external_env_dir / env_file.name).write_text(
        "\n".join(
            f"{item['token_env']}=token-{connector_id}"
            for connector_id, item in preflight["connectors"].items()
        )
        + "\n",
        encoding="utf-8",
    )
    os.chmod(external_env_dir / env_file.name, 0o600)

    payload = live_preflight.build_connector_live_preflight(
        preflight_plan=plan,
        env_file=env_file,
        expected_env_file=env_file,
        enable_live=True,
        allow_localhost=True,
        http_runner=lambda _check, _token, _timeout: (_ for _ in ()).throw(AssertionError("must not call http")),
    )

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["read_only_http_attempted"] is False
    assert any(
        check["name"] == "live_preflight.env_file" and "symlink" in check["message"] and str(env_parent) in check["message"]
        for check in payload["checks"]
    )


def test_live_preflight_symlink_component_ignores_darwin_var_alias() -> None:
    var_path = Path("/var")
    if not var_path.is_symlink() or var_path.resolve(strict=False) != Path("/private/var"):
        pytest.skip("Darwin /var alias is not present")

    assert live_preflight._symlink_component(var_path / "folders" / "synthetic" / "marketing-connectors.env") is None


def test_live_preflight_cli_prints_claim_boundary(tmp_path: Path, capsys) -> None:
    rc = live_preflight.main([
        "--write-template",
        str(tmp_path / "marketing-live-preflight.json"),
    ])

    assert rc == 2
    out = capsys.readouterr().out
    assert "status=BLOCKED" in out
    assert "complete_agentic_marketing_team=BLOCKED" in out
    assert "safe_claim=No safe read-only connector live-preflight claim yet." in out
