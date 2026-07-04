#!/usr/bin/env python3
"""Import redacted aggregate marketing metrics CSV into a performance snapshot.

This helper is an offline bridge for operator-provided exports. It accepts one
redacted aggregate CSV row per required feedback channel and writes the canonical
no-secret JSON snapshot consumed by connector readiness, performance analysis,
and marketing-team iteration helpers. It does not read env/auth files, call
connectors, export customer data, publish, schedule, send, or mutate external
systems.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

try:
    import operator_marketing_connector_readiness as connector_readiness
except ModuleNotFoundError:  # imported as scripts.operator_marketing_performance_snapshot_import in tests
    from scripts import operator_marketing_connector_readiness as connector_readiness  # type: ignore


DEFAULT_OUTPUT = connector_readiness.DEFAULT_PERFORMANCE_TEMPLATE
DEFAULT_CSV_TEMPLATE = DEFAULT_OUTPUT.with_name("redacted-performance-template.csv")
DEFAULT_DATE = dt.date.today().isoformat()
REQUIRED_COLUMNS = ("channel", "window", "impressions", "engagements", "clicks", "leads", "decisions", "followups")
OPTIONAL_COLUMNS = ("top_assets",)
TEXT_COLUMNS = ("channel", "window", "source", "top_assets", "decisions", "followups")
MAX_CELL_CHARS = 600
MAX_SOURCE_CHARS = 160
FORMULA_PREFIX_RE = re.compile(r"^[=+@-]")
PROTECTED_VALUE_HINT_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:\.env|auth\.json)(?![A-Za-z0-9_.-])",
    re.IGNORECASE,
)


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "connector_auth_attempted": False,
        "connector_http_attempted": False,
        "customer_data_exported": False,
        "live_publish_attempted": False,
        "live_mutation_attempted": False,
    }


def _safe_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def _split_list(value: str) -> list[str]:
    parts = re.split(r"\s*[|;]\s*", value)
    result: list[str] = []
    for part in parts:
        cleaned = _safe_text(part)
        if cleaned and cleaned not in result:
            result.append(cleaned)
    return result


def template_rows() -> list[dict[str, str]]:
    return [
        {
            "channel": channel,
            "window": "",
            "impressions": "",
            "engagements": "",
            "clicks": "",
            "leads": "",
            "top_assets": "",
            "decisions": "",
            "followups": "",
        }
        for channel in connector_readiness.REQUIRED_FEEDBACK_CHANNELS
    ]


def _template_csv_text() -> str:
    from io import StringIO

    buffer = StringIO()
    writer = csv.DictWriter(buffer, fieldnames=[*REQUIRED_COLUMNS, *OPTIONAL_COLUMNS])
    writer.writeheader()
    writer.writerows(template_rows())
    return buffer.getvalue()


def write_template(*, output: Path = DEFAULT_CSV_TEMPLATE, overwrite: bool = False) -> dict[str, Any]:
    output = output.expanduser()
    errors: list[str] = []
    if connector_readiness._protected_path(output):
        errors.append(f"template output uses protected path: {output}")
    if output.is_symlink():
        errors.append(f"template output is a symlink: {output}")
    if output.exists() and not overwrite:
        errors.append(f"template output already exists: {output}")
    payload: dict[str, Any] = {
        "status": "REVISE" if errors else "PASS",
        "template": {"type": "redacted-performance-csv-template", "path": str(output)} if not errors else {},
        "artifact": {"type": "redacted-performance-csv-template", "path": str(output)} if not errors else {},
        "errors": errors,
        "blocked": [],
        "required_columns": [*REQUIRED_COLUMNS, *OPTIONAL_COLUMNS],
        "required_channels": list(connector_readiness.REQUIRED_FEEDBACK_CHANNELS),
        "secret_policy": _secret_policy(),
        "live_actions_held": True,
    }
    if errors:
        payload["next_actions"] = ["Choose a non-protected output path or pass --overwrite intentionally for a local no-secret template."]
        return payload
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(_template_csv_text(), encoding="utf-8")
    payload["next_actions"] = [
        "Fill numeric metrics plus decisions/followups for every channel; keep the CSV redacted and aggregate-only.",
        f"Run python3 scripts/operator_marketing_performance_snapshot_import.py --csv {output} --output {DEFAULT_OUTPUT} --snapshot-date YYYY-MM-DD --json.",
    ]
    return payload


def _input_value_errors(label: str, value: str) -> list[str]:
    errors: list[str] = []
    if len(value) > MAX_CELL_CHARS:
        errors.append(f"{label} exceeds {MAX_CELL_CHARS} characters")
    if connector_readiness.SECRET_VALUE_RE.search(value):
        errors.append(f"{label} contains token-like or private-key-like content")
    if connector_readiness.PII_VALUE_RE.search(value):
        errors.append(f"{label} contains email or phone-like content")
    if connector_readiness.PROTECTED_PATH_RE.search(value) or PROTECTED_VALUE_HINT_RE.search(value):
        errors.append(f"{label} references a protected auth/raw-data path")
    if FORMULA_PREFIX_RE.search(value):
        errors.append(f"{label} looks like spreadsheet formula text")
    return errors


def _read_csv(path: Path) -> tuple[list[dict[str, str]], list[str], list[str]]:
    blocked: list[str] = []
    errors: list[str] = []
    expanded = path.expanduser()
    if connector_readiness._protected_path(expanded):
        errors.append(f"csv_path uses protected path: {expanded}")
        return [], blocked, errors
    try:
        text = expanded.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        blocked.append(f"csv_path is missing: {expanded}")
        return [], blocked, errors
    except OSError as exc:
        errors.append(f"csv_path cannot be read: {exc}")
        return [], blocked, errors
    if connector_readiness.SECRET_VALUE_RE.search(text):
        errors.append("csv contains token-like or private-key-like content")
        return [], blocked, errors
    if connector_readiness.PII_VALUE_RE.search(text):
        errors.append("csv contains email or phone-like content")
        return [], blocked, errors
    reader = csv.DictReader(text.splitlines())
    fieldnames = tuple(reader.fieldnames or ())
    missing_columns = [column for column in REQUIRED_COLUMNS if column not in fieldnames]
    if missing_columns:
        errors.append("csv missing required column(s): " + ", ".join(missing_columns))
        return [], blocked, errors
    unexpected_columns = [column for column in fieldnames if column not in REQUIRED_COLUMNS and column not in OPTIONAL_COLUMNS]
    if unexpected_columns:
        errors.append("csv has unsupported column(s): " + ", ".join(unexpected_columns))
        return [], blocked, errors
    return [{key: _safe_text(value) for key, value in row.items()} for row in reader], blocked, errors


def _metric(row: dict[str, str], channel: str, key: str, errors: list[str]) -> float:
    raw = _safe_text(row.get(key, ""))
    try:
        value = float(raw)
    except ValueError:
        errors.append(f"channel {channel or '<missing>'} metric {key} must be numeric")
        return 0.0
    if value < 0:
        errors.append(f"channel {channel or '<missing>'} metric {key} must be non-negative")
        return 0.0
    return int(value) if value.is_integer() else value


def _rows_to_snapshot(rows: list[dict[str, str]], *, snapshot_date: str, source: str) -> tuple[dict[str, Any], list[str], list[str]]:
    blocked: list[str] = []
    errors: list[str] = []
    if not connector_readiness.DATE_RE.match(snapshot_date):
        errors.append("snapshot_date must be YYYY-MM-DD")
    if not source or len(source) > MAX_SOURCE_CHARS:
        errors.append(f"source must be 1-{MAX_SOURCE_CHARS} characters")
    errors.extend(_input_value_errors("source", source))

    by_channel: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(rows, start=2):
        for column in TEXT_COLUMNS:
            if column in row:
                errors.extend(_input_value_errors(f"row {index} {column}", row.get(column, "")))
        channel = _safe_text(row.get("channel", "")).lower()
        if not channel:
            errors.append(f"row {index} channel is required")
            continue
        if channel not in connector_readiness.REQUIRED_FEEDBACK_CHANNELS:
            errors.append(f"row {index} channel is unsupported: {channel}")
            continue
        if channel in by_channel:
            errors.append(f"duplicate channel row: {channel}")
            continue
        decisions = _split_list(row.get("decisions", ""))
        followups = _split_list(row.get("followups", ""))
        if not decisions or not followups:
            errors.append(f"channel {channel} needs decisions and followups")
        metrics = {
            "impressions": _metric(row, channel, "impressions", errors),
            "engagements": _metric(row, channel, "engagements", errors),
            "clicks": _metric(row, channel, "clicks", errors),
            "leads": _metric(row, channel, "leads", errors),
        }
        by_channel[channel] = {
            "channel": channel,
            "window": _safe_text(row.get("window", "")),
            "metrics": metrics,
            "top_assets": _split_list(row.get("top_assets", "")),
            "decisions": decisions,
            "followups": followups,
        }
    missing_channels = [channel for channel in connector_readiness.REQUIRED_FEEDBACK_CHANNELS if channel not in by_channel]
    if missing_channels:
        blocked.append("csv missing required channel(s): " + ", ".join(missing_channels))
    snapshot = {
        "version": 1,
        "sample": False,
        "snapshot_date": snapshot_date,
        "source": source,
        "channels": [by_channel[channel] for channel in connector_readiness.REQUIRED_FEEDBACK_CHANNELS if channel in by_channel],
    }
    return snapshot, blocked, errors


def import_snapshot(
    *,
    csv_path: Path,
    output: Path = DEFAULT_OUTPUT,
    snapshot_date: str = DEFAULT_DATE,
    source: str = "redacted_csv_import",
    overwrite: bool = False,
) -> dict[str, Any]:
    output = output.expanduser()
    errors: list[str] = []
    blocked: list[str] = []
    if connector_readiness._protected_path(output):
        errors.append(f"output uses protected path: {output}")
    if output.is_symlink():
        errors.append(f"output is a symlink: {output}")
    if output.exists() and not overwrite:
        errors.append(f"output already exists: {output}")
    rows, read_blocked, read_errors = _read_csv(csv_path)
    blocked.extend(read_blocked)
    errors.extend(read_errors)
    snapshot: dict[str, Any] = {}
    if rows:
        snapshot, snapshot_blocked, snapshot_errors = _rows_to_snapshot(rows, snapshot_date=snapshot_date, source=source)
        blocked.extend(snapshot_blocked)
        errors.extend(snapshot_errors)
    if errors:
        status = "REVISE"
    elif blocked:
        status = "BLOCKED"
    else:
        status = "PASS"
    payload: dict[str, Any] = {
        "status": status,
        "csv_path": str(csv_path.expanduser()),
        "output": str(output),
        "snapshot_date": snapshot_date,
        "source": source,
        "channel_count": len(snapshot.get("channels", [])) if snapshot else 0,
        "required_channels": list(connector_readiness.REQUIRED_FEEDBACK_CHANNELS),
        "errors": errors,
        "blocked": blocked,
        "artifact": {},
        "secret_policy": _secret_policy(),
        "live_actions_held": True,
    }
    if status != "PASS":
        payload["next_actions"] = [
            "Export only redacted aggregate channel metrics with the required CSV columns.",
            "Include one row for every required feedback channel and no emails, phone numbers, tokens, auth paths, or raw customer data.",
        ]
        return payload
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(snapshot, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    payload.update(
        {
            "artifact": {"type": "performance-snapshot", "path": str(output)},
            "snapshot": snapshot,
            "next_actions": [
                f"Run python3 scripts/operator_marketing_connector_readiness.py --performance-snapshot {output} --json.",
                f"Run python3 scripts/operator_marketing_team_iteration.py --performance-snapshot {output} --write-performance-analysis --write-artifact --json after connector metadata is ready.",
            ],
        }
    )
    return payload


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", dest="csv_path", type=Path)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--write-template", type=Path)
    parser.add_argument("--write-default-template", action="store_true")
    parser.add_argument("--snapshot-date", default=DEFAULT_DATE)
    parser.add_argument("--source", default="redacted_csv_import")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    template_path = args.write_template
    if args.write_default_template:
        template_path = template_path or DEFAULT_CSV_TEMPLATE
    if template_path is not None and args.csv_path is None:
        payload = write_template(output=template_path, overwrite=bool(args.overwrite))
    elif args.csv_path is None:
        payload = {
            "status": "REVISE",
            "errors": ["--csv is required unless --write-template or --write-default-template is used"],
            "blocked": [],
            "artifact": {},
            "secret_policy": _secret_policy(),
            "live_actions_held": True,
            "next_actions": [
                "Run with --write-default-template to create a fillable CSV template, or pass --csv /path/to/redacted-performance.csv."
            ],
        }
    else:
        payload = import_snapshot(
            csv_path=args.csv_path,
            output=args.output,
            snapshot_date=str(args.snapshot_date),
            source=str(args.source),
            overwrite=bool(args.overwrite),
        )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        artifact = payload.get("artifact") if isinstance(payload.get("artifact"), dict) else {}
        if artifact:
            print(artifact.get("path", ""))
        for item in payload.get("blocked", []):
            print(f"blocked: {item}", file=sys.stderr)
        for error in payload.get("errors", []):
            print(f"error: {error}", file=sys.stderr)
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
