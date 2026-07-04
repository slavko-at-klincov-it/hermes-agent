#!/usr/bin/env python3
"""Shared command builder for the guarded marketing live target runner."""

from __future__ import annotations

import re
from pathlib import Path


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_BUNDLE_OUTPUT = Path("runtime/state/hermes-marketing-live-evidence/marketing-live-evidence-bundle.json")
DEFAULT_EVIDENCE_SIGNING_KEY = Path("secrets/hermes/marketing-live-evidence-ed25519-signing-key.pem")
DEFAULT_EVIDENCE_PUBLIC_KEY = Path("config/hermes/marketing-live-evidence-ed25519-public.pem")
DEFAULT_TARGET_RUNNER_PYTHON = Path("runtime/hermes/hermes-agent/.venv/bin/python")
APPROVED_TARGET_PYTHONS = {
    "python3",
    DEFAULT_TARGET_RUNNER_PYTHON.as_posix(),
    str((PROJECT_HOME / DEFAULT_TARGET_RUNNER_PYTHON).resolve(strict=False)),
}


def _q(value: Path | str) -> str:
    text = str(value)
    if re.match(r"^[A-Za-z0-9_./:=@+-]+$", text):
        return text
    return "'" + text.replace("'", "'\"'\"'") + "'"


def approved_target_python_errors(python: str | Path) -> list[str]:
    text = str(python).strip()
    if not text:
        return ["target python is empty"]
    if text in APPROVED_TARGET_PYTHONS:
        return []
    if Path(text).is_absolute():
        resolved = str(Path(text).expanduser().resolve(strict=False))
        if resolved in APPROVED_TARGET_PYTHONS:
            return []
    return [
        "target python is not approved; use one of: "
        + ", ".join(sorted(APPROVED_TARGET_PYTHONS))
    ]


def guarded_target_runner_command(
    *,
    workbench: Path = DEFAULT_WORKBENCH,
    bundle_output: Path = DEFAULT_BUNDLE_OUTPUT,
    evidence_signing_key: Path | None = DEFAULT_EVIDENCE_SIGNING_KEY,
    evidence_public_key: Path | None = DEFAULT_EVIDENCE_PUBLIC_KEY,
    python: str = str(DEFAULT_TARGET_RUNNER_PYTHON),
    target_python: str | None = None,
    enable_live: bool = True,
    write_report: bool = True,
    overwrite: bool = True,
) -> str:
    command: list[str] = [
        python,
        "scripts/operator_marketing_live_target_runner.py",
        "--workbench",
        str(workbench.expanduser()),
    ]
    if enable_live:
        command.append("--enable-live")
    if evidence_signing_key is not None:
        command.extend(["--evidence-signing-key", str(evidence_signing_key)])
    if evidence_public_key is not None:
        command.extend(["--evidence-public-key", str(evidence_public_key)])
    if target_python:
        command.extend(["--python", str(target_python)])
    command.extend(["--bundle-output", str(bundle_output)])
    if write_report:
        command.append("--write-report")
    if overwrite:
        command.append("--overwrite")
    command.append("--json")
    return " ".join(_q(part) for part in command)
