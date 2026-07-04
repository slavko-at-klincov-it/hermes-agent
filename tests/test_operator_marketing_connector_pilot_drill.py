import json

from scripts import operator_marketing_connector_pilot_drill as drill


def test_connector_pilot_drill_passes_and_keeps_live_boundary() -> None:
    payload = drill.build_connector_pilot_drill()

    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["safe_claim"] == (
        "Synthetic connector pilot drill passed with localhost read-only checks and dummy env values; "
        "no live external connector feedback loop or complete marketing team is proven."
    )
    assert payload["data"]["connector_count"] == 10
    assert payload["secret_policy"]["auth_files_read"] is False
    assert payload["secret_policy"]["real_env_files_read"] is False
    assert payload["secret_policy"]["synthetic_env_file_read"] is True
    assert payload["secret_policy"]["localhost_http_called"] is True
    assert payload["secret_policy"]["external_http_called"] is False
    assert payload["secret_policy"]["live_mutation_attempted"] is False
    assert payload["data"]["dummy_token_leak_count"] == 0
    assert any(check["name"] == "connector_pilot.local_feedback_contract" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "connector_pilot.live_preflight_disabled" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "connector_pilot.live_preflight_enabled_localhost" and check["status"] == "PASS" for check in payload["checks"])
    assert payload["data"]["child_results"]["connector_readiness"]["status"] == "BLOCKED"
    assert payload["data"]["child_results"]["live_preflight_disabled"]["status"] == "BLOCKED"
    assert payload["data"]["child_results"]["live_preflight_enabled_localhost"]["status"] == "PASS"


def test_connector_pilot_drill_cli_json(capsys) -> None:
    rc = drill.main(["--json"])

    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["data"]["dummy_token_leak_count"] == 0


def test_connector_pilot_drill_cli_prints_claim_boundary(capsys) -> None:
    rc = drill.main([])

    assert rc == 0
    out = capsys.readouterr().out
    assert "status=PASS" in out
    assert "complete_agentic_marketing_team=BLOCKED" in out
    assert (
        "safe_claim=Synthetic connector pilot drill passed with localhost read-only checks and dummy env values; "
        "no live external connector feedback loop or complete marketing team is proven."
    ) in out


def test_connector_pilot_drill_command_shapes_are_public_gate_paths() -> None:
    payload = drill.build_connector_pilot_drill()

    commands = payload["data"]["commands"]
    assert commands["connector_readiness"][1] == "scripts/operator_marketing_connector_readiness.py"
    assert commands["live_preflight_disabled"][1] == "scripts/operator_marketing_connector_live_preflight.py"
    assert commands["live_preflight_enabled_localhost"][1] == "scripts/operator_marketing_connector_live_preflight.py"
    assert "--enable-live" in commands["live_preflight_enabled_localhost"]
    assert "--allow-localhost" in commands["live_preflight_enabled_localhost"]


def test_connector_pilot_drill_detects_dummy_token_leak(monkeypatch) -> None:
    original = drill._run_json

    def leaking_run(cmd: list[str], *, timeout: float = 120.0) -> dict:
        result = original(cmd, timeout=timeout)
        if any(item.endswith("operator_marketing_connector_live_preflight.py") for item in cmd) and "--enable-live" in cmd:
            result["stdout"] = str(result["stdout"]) + "\nsynthetic-connector-token-linkedin-1\n"
        return result

    monkeypatch.setattr(drill, "_run_json", leaking_run)

    payload = drill.build_connector_pilot_drill()

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert any(check["name"] == "connector_pilot.secret_leak" and check["status"] == "REVISE" for check in payload["checks"])
