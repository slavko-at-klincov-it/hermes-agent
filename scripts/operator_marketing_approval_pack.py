#!/usr/bin/env python3
"""Create a draft-only human approval pack for a marketing-team run.

The helper reads only validator-safe Workbench Markdown. It selects a concrete
draft asset from an existing campaign sprint, assembles source/risk/approval
checks, and writes a validated `marketing-approval-pack` artifact. It never
publishes, schedules, sends, exports, authenticates connectors, changes budgets,
or mutates customer systems.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

try:
    import operator_marketing_team_status as team_status
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_approval_pack in tests
    from scripts import operator_marketing_team_status as team_status  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
MAX_NOTE_CHARS = 1800
MAX_SLUG_CHARS = 72
COMPLETE_TEAM_BLOCKED_GATES = [
    "human_approval_pack",
    "visible_agent_client_ids",
    "visible_route_preflight",
    "sidecar_readiness",
    "non_simulated_codex_gateway_smoke",
    "read_only_connector_live_preflight",
    "signed_target_evidence_bundle",
    "final_live_acceptance_pack",
    "explicit_operator_approval",
]
PROTECTED_VALUE_HINT_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:\.env|auth\.json)(?![A-Za-z0-9_.-])",
    re.IGNORECASE,
)
LIVE_ACTION_RE = re.compile(
    r"\b(?:publish|publiziere|veroeffentliche|veröffentliche|poste|post live|"
    r"schedule|terminiere|send|sende|versende|export|exportiere|authenticate|"
    r"auth|connect|verbinde|launch|starte|budget|activate|aktiviere|crm update|"
    r"ticket schliessen|ticket schließen|close ticket)\b",
    re.IGNORECASE,
)
ASSET_TYPE_PRIORITY = (
    "short-video-script-pack",
    "repurposing-plan",
    "social-draft-pack",
    "podcast-production-pack",
    "newsletter-issue",
    "seo-content-brief",
    "ads-campaign-plan",
    "email-lifecycle-plan",
    "community-pr-plan",
)


def _slugify(value: str) -> str:
    lowered = value.strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered)
    lowered = lowered.strip("-")
    return (lowered or "marketing-approval-pack")[:MAX_SLUG_CHARS].strip("-") or "marketing-approval-pack"


def _rel(path: Path, workbench: Path) -> str:
    return path.relative_to(workbench).as_posix()


def _safe_text(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def _json_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value, ensure_ascii=False) for value in values) + "]"


def _unique(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = _safe_text(value)
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        result.append(cleaned)
    return result


def _safe_input_errors(values: list[tuple[str, str]]) -> list[str]:
    errors: list[str] = []
    for label, value in values:
        if len(value) > MAX_NOTE_CHARS:
            errors.append(f"{label} exceeds {MAX_NOTE_CHARS} characters")
        if validator.SECRET_VALUE_RE.search(value):
            errors.append(f"{label} contains token-like or private-key-like content")
        if validator.PROTECTED_PATH_RE.search(value) or PROTECTED_VALUE_HINT_RE.search(value):
            errors.append(f"{label} references a protected auth/raw-data path")
    return errors


def _claim_boundary(status: str) -> dict[str, Any]:
    normalized = str(status or "REVISE").upper()
    blocked_gates = list(COMPLETE_TEAM_BLOCKED_GATES)
    if normalized == "PASS":
        blocked_gates.remove("human_approval_pack")
    safe_claim = (
        "Draft approval pack prepared for human review; no explicit operator approval or live action is granted."
        if normalized == "PASS"
        else "No safe approval-pack claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not treat a draft approval pack as explicit operator approval or a complete live marketing team.",
        "execution_scope": "draft_human_approval_pack",
        "status_pass_meaning": (
            "PASS means a local draft approval pack was prepared from Workbench artifacts for human review. "
            "It does not approve publishing, scheduling, sending, exporting, connector auth, budget changes, "
            "CRM/support mutations, target evidence, final acceptance, or the explicit operator approval gate."
        ),
        "blocked_gates": blocked_gates,
    }


def _attach_claim_boundary(payload: dict[str, Any]) -> None:
    payload["claim_boundary"] = _claim_boundary(str(payload.get("status") or "REVISE").upper())


def _read_artifact(path: Path) -> tuple[dict[str, str], str, dict[str, str]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    frontmatter, body = validator._parse_frontmatter(text)
    return frontmatter, body, validator._section_content(body)


def _manifest_records(workbench: Path, run: dict[str, Any]) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    source_path = str(run.get("path") or "")
    if not source_path:
        return records
    path = workbench / source_path
    if not path.is_file():
        return records
    _frontmatter, _body, sections = _read_artifact(path)
    for relative in validator._manifest_paths(sections.get("Artifact Manifest", "")):
        if relative.startswith("/") or ".." in Path(relative).parts:
            continue
        artifact_path = workbench / relative
        if not artifact_path.is_file():
            continue
        try:
            frontmatter, _body, _sections = _read_artifact(artifact_path)
        except OSError:
            continue
        artifact_type = frontmatter.get("type", "")
        if artifact_type:
            records.append({"relative_path": relative, "type": artifact_type, "path": str(artifact_path)})
    return records


def _select_asset(workbench: Path, run: dict[str, Any], requested: str) -> dict[str, Any]:
    records = _manifest_records(workbench, run)
    requested_text = requested.lower()
    selected = None
    if requested_text:
        for record in records:
            haystack = f"{record.get('relative_path', '')} {record.get('type', '')}".lower()
            if requested_text in haystack:
                selected = record
                break
    if selected is None:
        by_type = {record.get("type", ""): record for record in records}
        for artifact_type in ASSET_TYPE_PRIORITY:
            if artifact_type in by_type:
                selected = by_type[artifact_type]
                break
    if selected is None and records:
        selected = records[0]
    if selected is None:
        return {"relative_path": "", "type": "", "excerpt": "", "section": ""}

    path = Path(str(selected.get("path") or ""))
    _frontmatter, _body, sections = _read_artifact(path)
    preferred_sections = (
        "Daily Short Scripts",
        "Hook Matrix",
        "Toilet Talk Cutdown",
        "Asset Matrix",
        "Channel Adaptations",
        "Source Assets",
        "LinkedIn Drafts",
        "Episode Angle",
        "Main Story",
        "Outline",
        "Copy Variants",
        "Body Drafts",
        "Replies / Comment Drafts",
        "Summary",
    )
    section_name = ""
    excerpt = ""
    for name in preferred_sections:
        content = sections.get(name, "").strip()
        if content:
            section_name = name
            excerpt = content
            break
    if len(excerpt) > 1200:
        excerpt = excerpt[:1200].rstrip() + "\n\n[truncated for approval pack]"
    return {
        "relative_path": str(selected.get("relative_path") or ""),
        "type": str(selected.get("type") or ""),
        "section": section_name,
        "excerpt": excerpt,
    }


def _select_run(runs: list[Any], requested: str) -> tuple[dict[str, Any], list[str]]:
    valid_runs = [run for run in runs if isinstance(run, dict)]
    if not requested:
        return (valid_runs[0] if valid_runs else {}, [])
    matches = []
    for run in valid_runs:
        path = str(run.get("path") or "")
        source_file = str(run.get("source_file") or "")
        haystack = f"{path} {source_file}"
        if requested == path or requested == source_file or requested in haystack:
            matches.append(run)
    if not matches:
        return {}, ["source_run did not match any marketing-team run"]
    if len(matches) > 1:
        return {}, ["source_run matched multiple marketing-team runs; use the full relative path"]
    return matches[0], []


def _select_source_iteration(iterations: list[Any], run_path: str) -> dict[str, Any]:
    for iteration in iterations:
        if not isinstance(iteration, dict):
            continue
        if str(iteration.get("source_run_path") or "") == run_path:
            relative_path = str(iteration.get("path") or "")
            return {
                "relative_path": relative_path,
                "path": relative_path,
                "date": str(iteration.get("date") or ""),
                "summary": str(iteration.get("summary") or ""),
            }
    return {"relative_path": "", "path": "", "date": "", "summary": ""}


def _frontmatter(*, date: str, sources: list[str], tags: list[str]) -> str:
    return "\n".join(
        [
            "---",
            "type: marketing-approval-pack",
            f"date: {date}",
            f"sources: {_json_list(sources[:24])}",
            f"tags: {_json_list(tags[:16])}",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _source_paths(run: dict[str, Any], asset: dict[str, Any], iteration: dict[str, Any]) -> list[str]:
    sources: list[str] = []
    for value in (
        run.get("path"),
        iteration.get("relative_path"),
        (run.get("review") or {}).get("path") if isinstance(run.get("review"), dict) else "",
        (run.get("handoff") or {}).get("path") if isinstance(run.get("handoff"), dict) else "",
        asset.get("relative_path"),
    ):
        if value:
            sources.append(str(value))
    return _unique(sources)


def _markdown(payload: dict[str, Any], *, date: str) -> str:
    run = payload.get("selected_run") if isinstance(payload.get("selected_run"), dict) else {}
    asset = payload.get("selected_asset") if isinstance(payload.get("selected_asset"), dict) else {}
    iteration = payload.get("source_iteration") if isinstance(payload.get("source_iteration"), dict) else {}
    review = run.get("review") if isinstance(run.get("review"), dict) else {}
    held = payload.get("held_live_actions") if isinstance(payload.get("held_live_actions"), list) else []
    note = str(payload.get("operator_note") or "")
    sources = payload.get("sources") if isinstance(payload.get("sources"), list) else []
    claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
    excerpt = str(asset.get("excerpt") or "- No concrete asset excerpt found; revise the source sprint first.")
    return (
        _frontmatter(date=date, sources=[str(item) for item in sources], tags=["marketing-team", "approval", "draft-only"])
        + "# Marketing Approval Pack\n\n"
        + "## Summary\n\n"
        + f"Draft-only human approval pack for `{asset.get('relative_path', 'no selected asset')}` from `{run.get('path', 'no source run')}`. "
        + "This artifact prepares a decision; it does not approve, publish, schedule, send, export, authenticate, or mutate anything.\n\n"
        + "## Claim Boundary\n\n"
        + f"- complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}\n"
        + f"- safe_claim={claim_boundary.get('safe_claim', 'No safe approval-pack claim yet.')}\n"
        + "- explicit_operator_approval remains BLOCKED until a separate target-environment approval workflow is run by the operator.\n\n"
        + "## Source Run\n\n"
        + f"- Run: `{run.get('path', 'missing')}`\n"
        + f"- Iteration: `{iteration.get('relative_path') or 'missing'}`\n"
        + f"- Review: `{review.get('path', 'missing')}`\n"
        + f"- Review verdict: `{review.get('approval_verdict', 'missing')}`\n"
        + f"- Live status: `{run.get('live_status', 'blocked_until_human_approval')}`\n"
        + (f"- Operator note: {note}\n" if note else "")
        + "\n"
        + "## Selected Asset\n\n"
        + f"- Path: `{asset.get('relative_path', 'missing')}`\n"
        + f"- Type: `{asset.get('type', 'missing')}`\n"
        + f"- Section: `{asset.get('section', 'missing')}`\n\n"
        + excerpt
        + "\n\n"
        + "## Evidence Checklist\n\n"
        + "- [ ] Current technical claims have URL sources.\n"
        + "- [ ] Customer examples are redacted and generalized.\n"
        + "- [ ] The selected asset links back to the source run and review artifact.\n"
        + "- [ ] Unsupported claims are rewritten as assumptions or removed.\n\n"
        + "## Risk Review\n\n"
        + "- Draft may contain unverified technical claims until source review is complete.\n"
        + "- Draft may need brand voice polish before public reuse.\n"
        + "- Draft must not include private customer, token, auth, or raw attachment details.\n"
        + "- Review verdict remains a blocker unless explicitly changed by a human approval artifact outside this helper.\n\n"
        + "## Human Approval Checklist\n\n"
        + "- [ ] Operator selected this exact asset for live preparation.\n"
        + "- [ ] Operator accepted channel, audience, and CTA.\n"
        + "- [ ] Operator accepted source/risk checklist.\n"
        + "- [ ] Operator explicitly approved the later live workflow in the target system.\n\n"
        + "## Live Action Hold\n\n"
        + "- No publish, schedule, send, export, connector auth, ad launch, budget change, CRM activation, ticket closure, or customer communication is approved here.\n"
        + ("- Held live-action request(s): " + "; ".join(str(item) for item in held) + "\n" if held else "- No live-action request approved by this pack.\n")
        + "\n"
        + "## Open Questions\n\n"
        + "- Which source URL still needs to be attached?\n"
        + "- Which final channel copy should be prepared after approval?\n"
        + "- Which live workflow preflight must run before external mutation?\n\n"
        + "## Follow-ups\n\n"
        + "- Run `scripts/operator_workbench_validate.py --json` after writing this pack.\n"
        + "- If approved later, run the relevant target-environment preflight before any live action.\n"
        + "- Keep this approval pack as local evidence, not as a live-system instruction.\n\n"
        + "## Agentic Provenance\n\n"
        + "- role_id: `marketing-team`\n"
        + "- artifact_type: `marketing-approval-pack`\n"
        + "- generation_mode: deterministic_builder\n"
        + "- live_codex_worker: false\n"
    )


def build_approval_pack(
    *,
    workbench: Path,
    operator_note: str = "",
    asset: str = "",
    source_run: str = "",
    limit: int = 5,
    require_runs: bool = True,
    write_artifact: bool = False,
    date: str = DEFAULT_DATE,
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    note = _safe_text(operator_note)
    requested_asset = _safe_text(asset)
    requested_run = _safe_text(source_run)
    errors = _safe_input_errors([("operator_note", note), ("asset", requested_asset), ("source_run", requested_run)])
    held_live_actions = _unique(LIVE_ACTION_RE.findall(note + " " + requested_asset))
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        errors.append("workbench validation is not PASS")
    status_payload = team_status.build_status(workbench=workbench, limit=max(1, limit), require_runs=require_runs)
    if status_payload.get("status") != "PASS":
        errors.extend(str(item) for item in status_payload.get("errors", []))
    runs = status_payload.get("runs") if isinstance(status_payload.get("runs"), list) else []
    iterations = status_payload.get("iterations") if isinstance(status_payload.get("iterations"), list) else []
    if require_runs and not runs and "no marketing-team runs found" not in errors:
        errors.append("no marketing-team runs found")
    selected_run, run_errors = _select_run(runs, requested_run)
    errors.extend(run_errors)
    selected_run_path = str(selected_run.get("path") or "")
    source_iteration = _select_source_iteration(iterations, selected_run_path) if selected_run_path else {"relative_path": "", "path": "", "date": "", "summary": ""}
    selected_asset = _select_asset(workbench, selected_run, requested_asset) if selected_run else {"relative_path": "", "type": "", "excerpt": "", "section": ""}
    if selected_run and not selected_asset.get("relative_path"):
        errors.append("no selectable draft asset found in the latest marketing-team run")

    payload: dict[str, Any] = {
        "status": "PASS" if not errors else "REVISE",
        "workbench": str(workbench),
        "run_count": len(runs),
        "selected_run": selected_run,
        "source_iteration": source_iteration,
        "selected_asset": selected_asset,
        "operator_note": note,
        "source_run": requested_run,
        "held_live_actions": held_live_actions,
        "errors": _unique(errors),
        "sources": _source_paths(selected_run, selected_asset, source_iteration) if selected_run else [],
        "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
        "secret_policy": _secret_policy(),
    }
    _attach_claim_boundary(payload)
    if write_artifact and not errors:
        source_slug = _slugify(str(selected_asset.get("relative_path") or note or "marketing-approval-pack"))
        artifact_path = workbench / "marketing" / "approvals" / f"{date}-{source_slug}-approval-pack.md"
        if artifact_path.exists() and not overwrite:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).append(f"artifact already exists: {_rel(artifact_path, workbench)}")
            _attach_claim_boundary(payload)
        else:
            artifact_path.parent.mkdir(parents=True, exist_ok=True)
            artifact_path.write_text(_markdown(payload, date=date), encoding="utf-8")
            payload["artifact"] = {"relative_path": _rel(artifact_path, workbench), "path": str(artifact_path)}
            artifact_errors = validator.validate_markdown_file(artifact_path, workbench, template=False)
            if artifact_errors:
                payload["status"] = "REVISE"
                payload.setdefault("errors", []).extend(artifact_errors)
                _attach_claim_boundary(payload)
                artifact_path.write_text(_markdown(payload, date=date), encoding="utf-8")
    return payload


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--operator-note", default="")
    parser.add_argument("--asset", default="")
    parser.add_argument("--source-run", default="")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--require-runs", action="store_true")
    parser.add_argument("--write-artifact", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_approval_pack(
        workbench=Path(args.workbench),
        operator_note=str(args.operator_note),
        asset=str(args.asset),
        source_run=str(args.source_run),
        limit=max(1, int(args.limit)),
        require_runs=bool(args.require_runs),
        write_artifact=bool(args.write_artifact),
        date=str(args.date),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe approval-pack claim yet.')}")
        asset = payload.get("selected_asset") if isinstance(payload.get("selected_asset"), dict) else {}
        print(f"asset={asset.get('relative_path', '')}")
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
