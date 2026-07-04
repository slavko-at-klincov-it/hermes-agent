#!/usr/bin/env python3
"""Check or apply tracked Hermes runtime overlays.

Selected Hermes components execute from the ignored live runtime tree, but
their durable source lives under ``overlays/hermes-agent`` in this repository.
This script keeps those copies in sync without reading secrets.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_OVERLAY_ROOT = PROJECT_HOME / "overlays" / "hermes-agent"
DEFAULT_RUNTIME_ROOT = PROJECT_HOME / "runtime" / "hermes" / "hermes-agent"
OVERLAY_FILES = (
    "tools/codex_bridge_gateway.py",
    "tools/codex_delegate_tool.py",
    "gateway/codex_orchestrator.py",
    "gateway/qwen_codex_router.py",
    "gateway/run.py",
)


@dataclass
class FileResult:
    path: str
    status: str
    message: str
    source: str
    target: str
    source_sha256: str | None = None
    target_sha256: str | None = None


@dataclass
class OverlayReport:
    status: str = "PASS"
    files: list[FileResult] = field(default_factory=list)
    next_actions: list[str] = field(default_factory=list)

    def add(self, result: FileResult) -> None:
        if result.status != "PASS":
            self.status = "REVISE"
        self.files.append(result)

    def action(self, message: str) -> None:
        if message not in self.next_actions:
            self.next_actions.append(message)

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "files": [item.__dict__ for item in self.files],
            "next_actions": self.next_actions,
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": False,
                "file_contents_printed": False,
            },
        }


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _file_result(path: str, source: Path, target: Path) -> FileResult:
    if not source.exists():
        return FileResult(path, "REVISE", "tracked overlay file is missing", str(source), str(target))
    if not source.is_file():
        return FileResult(path, "REVISE", "tracked overlay path is not a file", str(source), str(target))
    source_hash = _hash_file(source)
    if not target.exists():
        return FileResult(path, "REVISE", "runtime file is missing", str(source), str(target), source_hash, None)
    if not target.is_file():
        return FileResult(path, "REVISE", "runtime path is not a file", str(source), str(target), source_hash, None)
    target_hash = _hash_file(target)
    if source_hash != target_hash:
        return FileResult(path, "REVISE", "runtime file differs from tracked overlay", str(source), str(target), source_hash, target_hash)
    return FileResult(path, "PASS", "runtime file matches tracked overlay", str(source), str(target), source_hash, target_hash)


def evaluate(
    *,
    overlay_root: Path,
    runtime_root: Path,
    apply_changes: bool = False,
    overlay_files: tuple[str, ...] = OVERLAY_FILES,
) -> OverlayReport:
    report = OverlayReport()
    for rel_path in overlay_files:
        source = overlay_root / rel_path
        target = runtime_root / rel_path
        before = _file_result(rel_path, source, target)
        if apply_changes and before.status != "PASS" and source.exists() and source.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            target.chmod(source.stat().st_mode & 0o777)
            after = _file_result(rel_path, source, target)
            if after.status == "PASS":
                after.message = "applied tracked overlay to runtime"
            report.add(after)
        else:
            report.add(before)

    if report.status != "PASS":
        report.action("Run `python3 scripts/apply_codex_bridge_overlay.py --apply`, restart affected Hermes services, then rerun live preflight.")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overlay-root", type=Path, default=DEFAULT_OVERLAY_ROOT)
    parser.add_argument("--runtime-root", type=Path, default=DEFAULT_RUNTIME_ROOT)
    parser.add_argument("--apply", action="store_true", help="Copy tracked overlay files into the live runtime before checking.")
    parser.add_argument("--check", action="store_true", help="Check only. This is the default when --apply is absent.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = evaluate(
        overlay_root=args.overlay_root,
        runtime_root=args.runtime_root,
        apply_changes=args.apply,
    )
    payload = report.as_dict()
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"status={payload['status']}")
        for item in payload["files"]:
            print(f"{item['status']} {item['path']}: {item['message']}")
        if payload["next_actions"]:
            print("next_actions:")
            for action in payload["next_actions"]:
                print(f"- {action}")
    return 0 if report.status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
