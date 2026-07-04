import json
from pathlib import Path

from scripts import operator_marketing_connector_readiness as connectors


def _configured_contract() -> dict:
    payload = connectors.connector_template_payload()
    for connector_id, item in payload["connectors"].items():
        item["status"] = "configured"
        item["mode"] = "read_only"
        item["human_approval_required"] = True
        item["token_env"] = f"HERMES_MARKETING_{connector_id.upper().replace('-', '_')}_READ_TOKEN"
    return payload


def _valid_snapshot() -> dict:
    payload = connectors.performance_snapshot_template_payload()
    payload["sample"] = False
    payload["snapshot_date"] = "2026-06-26"
    for item in payload["channels"]:
        item["metrics"] = {"impressions": 100, "engagements": 10, "clicks": 4, "leads": 1}
        item["decisions"] = [f"Keep testing {item['channel']} angle."]
        item["followups"] = [f"Create one new draft for {item['channel']}."]
    return payload


def test_connector_readiness_writes_no_secret_templates_and_blocks_missing_inputs(tmp_path: Path) -> None:
    connector_template = tmp_path / "marketing-connectors.json"
    performance_template = tmp_path / "marketing-performance-snapshot.json"

    payload = connectors.build_connector_readiness(
        connector_template=connector_template,
        performance_template=performance_template,
    )

    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["connector_auth_attempted"] is False
    assert payload["secret_policy"]["live_mutation_attempted"] is False
    assert connector_template.exists()
    assert performance_template.exists()
    connector_payload = json.loads(connector_template.read_text(encoding="utf-8"))
    assert connector_payload["live_mutations"]["publish"] is False
    assert all("token_env" in item for item in connector_payload["connectors"].values())
    assert "sk-" not in connector_template.read_text(encoding="utf-8")
    assert json.loads(performance_template.read_text(encoding="utf-8"))["sample"] is True
    assert any(check["name"] == "connectors.config" and check["status"] == "BLOCKED" for check in payload["checks"])
    assert any(check["name"] == "performance_feedback.snapshot" and check["status"] == "BLOCKED" for check in payload["checks"])


def test_connector_readiness_default_templates_are_idempotent_when_current(tmp_path: Path) -> None:
    connector_template = tmp_path / "marketing-connectors.json"
    performance_template = tmp_path / "marketing-performance-snapshot.json"

    first = connectors.build_connector_readiness(
        connector_template=connector_template,
        performance_template=performance_template,
    )
    second = connectors.build_connector_readiness(
        connector_template=connector_template,
        performance_template=performance_template,
    )

    assert first["status"] == "BLOCKED"
    assert second["status"] == "BLOCKED"
    assert not any(check["status"] == "REVISE" for check in second["checks"])
    assert any(check["name"] == "templates.connector_config" and check["status"] == "PASS" for check in second["checks"])
    assert any(check["name"] == "templates.performance_snapshot" and check["status"] == "PASS" for check in second["checks"])


def test_connector_readiness_accepts_filled_templates_without_overwrite(tmp_path: Path) -> None:
    connector_template = tmp_path / "marketing-connectors.json"
    performance_template = tmp_path / "marketing-performance-snapshot.json"
    connector_template.write_text(json.dumps(_configured_contract()), encoding="utf-8")
    performance_template.write_text(json.dumps(_valid_snapshot()), encoding="utf-8")

    payload = connectors.build_connector_readiness(
        connector_config=connector_template,
        performance_snapshot=performance_template,
        connector_template=connector_template,
        performance_template=performance_template,
    )

    assert payload["status"] == "BLOCKED"
    assert not any(check["status"] == "REVISE" for check in payload["checks"])
    assert payload["data"]["local_feedback_contract_status"] == "PASS"
    assert any(check["name"] == "templates.connector_config" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "templates.performance_snapshot" and check["status"] == "PASS" for check in payload["checks"])
    assert any(
        "operator_marketing_connector_readiness.py --write-default-templates --json" in command
        for command in payload["data"]["next_commands"]
    )
    assert any(
        "operator_marketing_connector_live_preflight.py --write-default-template --json" in command
        for command in payload["data"]["next_commands"]
    )


def test_connector_readiness_accepts_read_only_contract_and_feedback_but_keeps_live_blocked(tmp_path: Path) -> None:
    connector_config = tmp_path / "connectors.json"
    performance_snapshot = tmp_path / "snapshot.json"
    connector_config.write_text(json.dumps(_configured_contract()), encoding="utf-8")
    performance_snapshot.write_text(json.dumps(_valid_snapshot()), encoding="utf-8")

    payload = connectors.build_connector_readiness(
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
    )

    assert payload["status"] == "BLOCKED"
    assert any(check["name"] == "connectors.configured" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "connectors.live_mutations" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "performance_feedback.channels" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "performance_feedback.decisions" and check["status"] == "PASS" for check in payload["checks"])
    assert payload["data"]["local_feedback_contract_status"] == "PASS"
    assert "operator_marketing_connector_readiness.py --json" in " ".join(payload["data"]["next_commands"])
    assert "operator_marketing_connector_pilot_drill.py --json" in " ".join(payload["data"]["next_commands"])
    assert any(check["name"] == "local_feedback.contract" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "connectors.live_auth_preflight" and check["status"] == "BLOCKED" for check in payload["checks"])


def test_connector_readiness_auto_discovers_default_inputs(tmp_path: Path, monkeypatch) -> None:
    connector_config = tmp_path / "runtime" / "state" / "marketing-connectors.json"
    performance_snapshot = tmp_path / "runtime" / "state" / "marketing-performance-snapshot.json"
    connector_config.parent.mkdir(parents=True)
    connector_config.write_text(json.dumps(_configured_contract()), encoding="utf-8")
    performance_snapshot.write_text(json.dumps(_valid_snapshot()), encoding="utf-8")
    monkeypatch.setattr(connectors, "DEFAULT_CONNECTOR_TEMPLATE", connector_config)
    monkeypatch.setattr(connectors, "DEFAULT_PERFORMANCE_TEMPLATE", performance_snapshot)

    payload = connectors.build_connector_readiness(use_default_inputs=True)

    assert payload["status"] == "BLOCKED"
    assert payload["data"]["default_inputs"] == {
        "enabled": True,
        "connector_config": str(connector_config),
        "performance_snapshot": str(performance_snapshot),
    }
    assert payload["data"]["local_feedback_contract_status"] == "PASS"
    assert any(check["name"] == "local_feedback.contract" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "connectors.live_auth_preflight" and check["status"] == "BLOCKED" for check in payload["checks"])
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["connector_auth_attempted"] is False


def test_connector_readiness_cli_auto_discovers_default_inputs(tmp_path: Path, monkeypatch, capsys) -> None:
    connector_config = tmp_path / "marketing-connectors.json"
    performance_snapshot = tmp_path / "marketing-performance-snapshot.json"
    connector_config.write_text(json.dumps(_configured_contract()), encoding="utf-8")
    performance_snapshot.write_text(json.dumps(_valid_snapshot()), encoding="utf-8")
    monkeypatch.setattr(connectors, "DEFAULT_CONNECTOR_TEMPLATE", connector_config)
    monkeypatch.setattr(connectors, "DEFAULT_PERFORMANCE_TEMPLATE", performance_snapshot)

    returncode = connectors.main(["--json"])

    assert returncode == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["data"]["default_inputs"]["connector_config"] == str(connector_config)
    assert payload["data"]["default_inputs"]["performance_snapshot"] == str(performance_snapshot)
    assert payload["data"]["local_feedback_contract_status"] == "PASS"
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["token_printed"] is False


def test_connector_readiness_revises_live_mutation_modes(tmp_path: Path) -> None:
    contract = _configured_contract()
    contract["connectors"]["linkedin"]["mode"] = "publish"
    contract["live_mutations"]["publish"] = True
    connector_config = tmp_path / "connectors.json"
    performance_snapshot = tmp_path / "snapshot.json"
    connector_config.write_text(json.dumps(contract), encoding="utf-8")
    performance_snapshot.write_text(json.dumps(_valid_snapshot()), encoding="utf-8")

    payload = connectors.build_connector_readiness(
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
    )

    assert payload["status"] == "REVISE"
    assert any(check["name"] == "connectors.modes" and check["status"] == "REVISE" for check in payload["checks"])
    assert any(check["name"] == "connectors.live_mutations" and check["status"] == "REVISE" for check in payload["checks"])


def test_connector_readiness_revises_pii_or_secret_snapshot(tmp_path: Path) -> None:
    connector_config = tmp_path / "connectors.json"
    performance_snapshot = tmp_path / "snapshot.json"
    snapshot = _valid_snapshot()
    snapshot["channels"][0]["top_assets"] = ["customer@example.com"]
    connector_config.write_text(json.dumps(_configured_contract()), encoding="utf-8")
    performance_snapshot.write_text(json.dumps(snapshot), encoding="utf-8")

    payload = connectors.build_connector_readiness(
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
    )

    assert payload["status"] == "REVISE"
    assert any(check["name"] == "performance_feedback.redaction" and check["status"] == "REVISE" for check in payload["checks"])


def test_connector_readiness_refuses_protected_paths(tmp_path: Path) -> None:
    protected = tmp_path / "secrets" / "auth.json"
    protected.parent.mkdir(parents=True)
    protected.write_text("{}", encoding="utf-8")

    payload = connectors.build_connector_readiness(connector_config=protected)

    assert payload["status"] == "REVISE"
    assert any(check["name"] == "connectors.config" and check["status"] == "REVISE" for check in payload["checks"])
