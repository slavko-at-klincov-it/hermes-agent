import json
from pathlib import Path

from scripts import operator_marketing_connector_readiness as connectors
from scripts import operator_marketing_performance_snapshot_import as importer


def _valid_csv() -> str:
    lines = ["channel,window,impressions,engagements,clicks,leads,top_assets,decisions,followups"]
    for index, channel in enumerate(connectors.REQUIRED_FEEDBACK_CHANNELS, start=1):
        lines.append(
            ",".join(
                [
                    channel,
                    "2026-W27",
                    str(1000 + index),
                    str(100 + index),
                    str(20 + index),
                    str(index % 3),
                    f"redacted-{channel}-asset",
                    f"Use {channel} as a redacted signal",
                    f"Create one {channel} draft",
                ]
            )
        )
    return "\n".join(lines) + "\n"


def test_performance_snapshot_import_writes_canonical_json(tmp_path: Path) -> None:
    source_csv = tmp_path / "redacted-performance.csv"
    output = tmp_path / "marketing-performance-snapshot.json"
    source_csv.write_text(_valid_csv(), encoding="utf-8")

    payload = importer.import_snapshot(
        csv_path=source_csv,
        output=output,
        snapshot_date="2026-06-29",
        source="redacted_csv_export",
    )

    assert payload["status"] == "PASS"
    assert payload["channel_count"] == len(connectors.REQUIRED_FEEDBACK_CHANNELS)
    assert payload["secret_policy"]["env_files_read"] is False
    written = json.loads(output.read_text(encoding="utf-8"))
    assert written["sample"] is False
    assert written["snapshot_date"] == "2026-06-29"
    assert written["source"] == "redacted_csv_export"
    assert [item["channel"] for item in written["channels"]] == list(connectors.REQUIRED_FEEDBACK_CHANNELS)
    assert written["channels"][0]["metrics"]["impressions"] > 0
    assert written["channels"][0]["decisions"]
    assert written["channels"][0]["followups"]


def test_performance_snapshot_import_writes_fillable_csv_template(tmp_path: Path) -> None:
    template = tmp_path / "redacted-performance-template.csv"

    payload = importer.write_template(output=template)

    assert payload["status"] == "PASS"
    assert payload["artifact"]["type"] == "redacted-performance-csv-template"
    text = template.read_text(encoding="utf-8")
    assert "channel,window,impressions,engagements,clicks,leads,decisions,followups,top_assets" in text
    for channel in connectors.REQUIRED_FEEDBACK_CHANNELS:
        assert f"{channel}," in text
    assert payload["secret_policy"]["env_files_read"] is False


def test_performance_snapshot_import_template_does_not_import_as_real_snapshot(tmp_path: Path) -> None:
    template = tmp_path / "redacted-performance-template.csv"
    output = tmp_path / "marketing-performance-snapshot.json"
    assert importer.write_template(output=template)["status"] == "PASS"

    payload = importer.import_snapshot(
        csv_path=template,
        output=output,
        snapshot_date="2026-06-29",
    )

    assert payload["status"] == "REVISE"
    assert any("must be numeric" in error for error in payload["errors"])
    assert any("needs decisions and followups" in error for error in payload["errors"])
    assert not output.exists()


def test_performance_snapshot_import_refuses_existing_template_without_overwrite(tmp_path: Path) -> None:
    template = tmp_path / "redacted-performance-template.csv"
    template.write_text("existing\n", encoding="utf-8")

    payload = importer.write_template(output=template)

    assert payload["status"] == "REVISE"
    assert any("already exists" in error for error in payload["errors"])
    assert template.read_text(encoding="utf-8") == "existing\n"


def test_performance_snapshot_import_main_requires_csv_or_template(capsys) -> None:
    rc = importer.main(["--json"])
    output = json.loads(capsys.readouterr().out)

    assert rc == 1
    assert output["status"] == "REVISE"
    assert "--csv is required" in output["errors"][0]


def test_performance_snapshot_import_blocks_missing_channel_without_write(tmp_path: Path) -> None:
    source_csv = tmp_path / "redacted-performance.csv"
    output = tmp_path / "marketing-performance-snapshot.json"
    rows = _valid_csv().splitlines()
    source_csv.write_text("\n".join(rows[:-1]) + "\n", encoding="utf-8")

    payload = importer.import_snapshot(
        csv_path=source_csv,
        output=output,
        snapshot_date="2026-06-29",
    )

    assert payload["status"] == "BLOCKED"
    assert any("missing required channel" in item for item in payload["blocked"])
    assert not output.exists()


def test_performance_snapshot_import_revises_pii_or_secret_without_write(tmp_path: Path) -> None:
    source_csv = tmp_path / "redacted-performance.csv"
    output = tmp_path / "marketing-performance-snapshot.json"
    source_csv.write_text(_valid_csv().replace("redacted-ads-asset", "customer@example.com"), encoding="utf-8")

    payload = importer.import_snapshot(
        csv_path=source_csv,
        output=output,
        snapshot_date="2026-06-29",
    )

    assert payload["status"] == "REVISE"
    assert any("email" in error or "phone-like" in error for error in payload["errors"])
    assert not output.exists()


def test_performance_snapshot_import_refuses_existing_output_without_overwrite(tmp_path: Path) -> None:
    source_csv = tmp_path / "redacted-performance.csv"
    output = tmp_path / "marketing-performance-snapshot.json"
    source_csv.write_text(_valid_csv(), encoding="utf-8")
    output.write_text("{}", encoding="utf-8")

    payload = importer.import_snapshot(
        csv_path=source_csv,
        output=output,
        snapshot_date="2026-06-29",
    )

    assert payload["status"] == "REVISE"
    assert any("already exists" in error for error in payload["errors"])


def test_performance_snapshot_import_refuses_protected_paths(tmp_path: Path) -> None:
    source_csv = tmp_path / "secrets" / "auth.json"
    source_csv.parent.mkdir(parents=True)
    source_csv.write_text(_valid_csv(), encoding="utf-8")
    output = tmp_path / "marketing-performance-snapshot.json"

    payload = importer.import_snapshot(
        csv_path=source_csv,
        output=output,
        snapshot_date="2026-06-29",
    )

    assert payload["status"] == "REVISE"
    assert any("protected path" in error for error in payload["errors"])
    assert payload["secret_policy"]["auth_files_read"] is False
    assert not output.exists()
