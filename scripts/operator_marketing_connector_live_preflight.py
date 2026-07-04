#!/usr/bin/env python3
"""Fail-closed live read-only preflight for marketing connectors.

This target-environment bridge turns the connector-readiness "separate live
preflight" blocker into an executable gate. By default it writes/validates only
no-secret JSON. It reads the dedicated connector env file and performs network
requests only with explicit ``--enable-live``. It never publishes, schedules,
sends, exports, changes ads/CRM/support state, prints token values, or prints
response bodies.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

try:
    import operator_marketing_path_safety as path_safety
    import operator_marketing_connector_readiness as connector_readiness
except ModuleNotFoundError:  # imported as scripts.operator_marketing_connector_live_preflight in tests
    from scripts import operator_marketing_path_safety as path_safety  # type: ignore
    from scripts import operator_marketing_connector_readiness as connector_readiness  # type: ignore


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_PREFLIGHT_TEMPLATE = PROJECT_HOME / "runtime" / "state" / "hermes-marketing-connectors" / "marketing-live-preflight.json"
DEFAULT_ENV_FILE = PROJECT_HOME / "secrets" / "hermes" / "marketing-connectors.env"

ALLOWED_LIVE_MODES = {"read_only", "approval_required"}
READ_ONLY_METHODS = {"GET", "HEAD"}
AUTH_TYPES = {"bearer", "none"}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
URL_SECRET_QUERY_RE = re.compile(r"(?i)(token|secret|password|pass|key|auth|credential)=")
COMPLETE_TEAM_BLOCKED_GATES = [
    "read_only_connector_live_preflight",
    "visible_agent_sidecars",
    "non_simulated_codex_gateway_smoke",
    "live_dispatch_evidence",
    "signed_target_evidence",
    "final_live_acceptance_pack",
    "explicit_operator_approval",
]

HttpRunner = Callable[[dict[str, Any], str, float], tuple[Any, ...]]


@dataclass
class Check:
    status: str
    name: str
    message: str


@dataclass
class Report:
    status: str = "PASS"
    checks: list[Check] = field(default_factory=list)
    next_actions: list[str] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)

    def add(self, status: str, name: str, message: str) -> None:
        order = {"PASS": 0, "INFO": 0, "BLOCKED": 1, "REVISE": 2}
        if order[status] > order[self.status]:
            self.status = status
        self.checks.append(Check(status, name, message))

    def action(self, message: str) -> None:
        if message not in self.next_actions:
            self.next_actions.append(message)

    def as_dict(
        self,
        *,
        env_file_read: bool = False,
        live_enabled: bool = False,
        read_only_http_attempted: bool = False,
    ) -> dict[str, Any]:
        return {
            "status": self.status,
            "checks": [check.__dict__ for check in self.checks],
            "next_actions": self.next_actions,
            "data": self.data,
            "claim_boundary": _claim_boundary(
                self.status,
                live_enabled=live_enabled,
                read_only_http_attempted=read_only_http_attempted,
            ),
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": env_file_read,
                "env_file_opt_in": env_file_read,
                "raw_customer_files_read": False,
                "token_printed": False,
                "response_body_printed": False,
                "live_enabled": live_enabled,
                "read_only_http_attempted": read_only_http_attempted,
                "live_mutation_attempted": False,
            },
        }


def _claim_boundary(status: str, *, live_enabled: bool, read_only_http_attempted: bool) -> dict[str, Any]:
    blocked_gates = list(COMPLETE_TEAM_BLOCKED_GATES)
    if status == "PASS" and live_enabled and read_only_http_attempted:
        blocked_gates.remove("read_only_connector_live_preflight")
    safe_claim = (
        "Read-only connector live preflight passed without mutation; no complete visible/live marketing team is proven."
        if status == "PASS" and live_enabled and read_only_http_attempted
        else "No safe read-only connector live-preflight claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim a complete visible/live marketing team from connector read-only preflight alone.",
        "execution_scope": "read_only_connector_live_preflight",
        "status_pass_meaning": (
            "PASS means the configured read-only connector checks returned expected statuses without mutation. "
            "It does not prove visible Discord agent sidecars, non-simulated Codex/Gateway execution, live dispatch evidence, "
            "signed target evidence, final acceptance, or operator approval."
        ),
        "blocked_gates": blocked_gates,
    }


def _same_path(left: Path | str, right: Path | str) -> bool:
    return Path(left).expanduser().resolve(strict=False) == Path(right).expanduser().resolve(strict=False)


def _write_json_template(path: Path, payload: dict[str, Any], *, overwrite: bool) -> str:
    if connector_readiness._protected_path(path):
        raise RuntimeError(f"refusing to write protected path: {path}")
    if path.expanduser().is_symlink():
        raise RuntimeError(f"refusing to write symlink path: {path}")
    if path.exists() and not overwrite:
        return "existing"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return "written"


def connector_live_preflight_template_payload() -> dict[str, Any]:
    base = connector_readiness.connector_template_payload()
    connectors: dict[str, Any] = {}
    for connector_id, item in base["connectors"].items():
        connectors[connector_id] = {
            "status": "missing",
            "mode": "read_only",
            "owner_agent": item["owner_agent"],
            "channel": item["channel"],
            "token_env": item["token_env"],
            "auth_type": "bearer",
            "human_approval_required": True,
            "read_checks": [
                {
                    "name": "fill_official_read_only_endpoint",
                    "method": "GET",
                    "url": "",
                    "expected_status": [200],
                }
            ],
            "notes": "No secrets here. Fill official read-only endpoints before --enable-live.",
        }
    return {
        "version": 1,
        "connectors": connectors,
        "live_mutations": {key: False for key in connector_readiness.LIVE_MUTATION_KEYS},
    }


def _symlink_component(path: Path) -> Path | None:
    return path_safety.symlink_component(path)


def _read_plan(path: Path | None, report: Report) -> dict[str, Any] | None:
    report.data["preflight_plan"] = str(path) if path else str(DEFAULT_PREFLIGHT_TEMPLATE)
    if path is None:
        report.add("BLOCKED", "live_preflight.plan", f"No live preflight plan supplied; expected {DEFAULT_PREFLIGHT_TEMPLATE}")
        report.action("Run operator_marketing_connector_live_preflight.py --write-default-template --json, then fill no-secret read-only endpoint metadata.")
        return None
    expanded = path.expanduser()
    if connector_readiness._protected_path(expanded):
        report.add("REVISE", "live_preflight.plan", f"Refusing protected path: {path}")
        return None
    try:
        text = expanded.read_text(encoding="utf-8")
    except FileNotFoundError:
        report.add("BLOCKED", "live_preflight.plan", f"Live preflight plan is missing: {path}")
        return None
    except OSError as exc:
        report.add("REVISE", "live_preflight.plan", f"Cannot read live preflight plan: {exc}")
        return None
    if connector_readiness.SECRET_VALUE_RE.search(text):
        report.add("REVISE", "live_preflight.plan", "Live preflight plan appears to contain a secret value")
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        report.add("REVISE", "live_preflight.plan", f"Live preflight plan JSON is malformed: {exc}")
        return None
    if not isinstance(payload, dict):
        report.add("REVISE", "live_preflight.plan", "Live preflight plan root must be an object")
        return None
    report.add("PASS", "live_preflight.plan", "Live preflight plan is readable and secret-free")
    return payload


def _safe_url(url: str, *, allow_localhost: bool) -> tuple[bool, str]:
    parsed = urllib.parse.urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return False, "url must be absolute"
    if parsed.scheme != "https":
        host = parsed.hostname or ""
        if not (allow_localhost and parsed.scheme == "http" and host in LOCAL_HOSTS):
            return False, "url must be https unless --allow-localhost is used for local tests"
    if URL_SECRET_QUERY_RE.search(parsed.query or ""):
        return False, "url query appears to contain a credential"
    if connector_readiness.PROTECTED_PATH_RE.search(parsed.path or ""):
        return False, "url path looks like a protected secret/customer-data path"
    return True, ""


def _expected_statuses(value: Any) -> list[int] | None:
    raw = value if isinstance(value, list) else [value]
    statuses: list[int] = []
    for item in raw:
        if not isinstance(item, int) or item < 200 or item > 299:
            return None
        statuses.append(item)
    return statuses or None


def _validate_plan(
    payload: dict[str, Any],
    report: Report,
    *,
    allow_localhost: bool,
) -> list[dict[str, Any]]:
    connectors = payload.get("connectors")
    if not isinstance(connectors, dict):
        report.add("REVISE", "live_preflight.schema", "connectors must be an object")
        return []
    missing = [connector_id for connector_id in connector_readiness.REQUIRED_CONNECTORS if connector_id not in connectors]
    if missing:
        report.add("REVISE", "live_preflight.required_connectors", "Live preflight missing connector(s): " + ", ".join(missing))
    else:
        report.add("PASS", "live_preflight.required_connectors", f"{len(connector_readiness.REQUIRED_CONNECTORS)} connector preflight contract(s) are present")

    live_mutations = payload.get("live_mutations")
    if not isinstance(live_mutations, dict):
        report.add("REVISE", "live_preflight.live_mutations", "live_mutations object is required and every key must be false")
    else:
        enabled = [key for key in connector_readiness.LIVE_MUTATION_KEYS if live_mutations.get(key) is not False]
        if enabled:
            report.add("REVISE", "live_preflight.live_mutations", "Live mutation flag(s) must stay false: " + ", ".join(enabled))
        else:
            report.add("PASS", "live_preflight.live_mutations", "Publish/send/schedule/export/auth/ads/CRM/support mutations are disabled")

    runnable: list[dict[str, Any]] = []
    unconfigured: list[str] = []
    bad_modes: list[str] = []
    bad_owner: list[str] = []
    bad_token_env: list[str] = []
    bad_checks: list[str] = []
    missing_approval: list[str] = []
    for connector_id, expected in connector_readiness.REQUIRED_CONNECTORS.items():
        raw = connectors.get(connector_id)
        if not isinstance(raw, dict):
            bad_checks.append(connector_id)
            continue
        status = str(raw.get("status") or "").strip()
        mode = str(raw.get("mode") or "").strip()
        owner_agent = str(raw.get("owner_agent") or "").strip()
        token_env = str(raw.get("token_env") or "").strip()
        auth_type = str(raw.get("auth_type") or "bearer").strip()
        approval = raw.get("human_approval_required")
        read_checks = raw.get("read_checks")
        if status not in connector_readiness.CONFIGURED_STATUSES:
            unconfigured.append(connector_id)
            continue
        if mode not in ALLOWED_LIVE_MODES:
            bad_modes.append(connector_id)
        if owner_agent != expected["owner_agent"]:
            bad_owner.append(connector_id)
        if not connector_readiness.ENV_NAME_RE.match(token_env) or connector_readiness.SECRET_VALUE_RE.search(token_env):
            bad_token_env.append(connector_id)
        if auth_type not in AUTH_TYPES:
            bad_checks.append(connector_id)
        if approval is not True:
            missing_approval.append(connector_id)
        if not isinstance(read_checks, list) or not read_checks:
            bad_checks.append(connector_id)
            continue
        normalized_checks: list[dict[str, Any]] = []
        for index, check in enumerate(read_checks):
            if not isinstance(check, dict):
                bad_checks.append(f"{connector_id}[{index}]")
                continue
            name = str(check.get("name") or f"read_check_{index + 1}").strip()
            method = str(check.get("method") or "").strip().upper()
            url = str(check.get("url") or "").strip()
            expected_status = _expected_statuses(check.get("expected_status", [200]))
            safe, reason = _safe_url(url, allow_localhost=allow_localhost)
            if method not in READ_ONLY_METHODS or not safe or expected_status is None:
                bad_checks.append(f"{connector_id}.{name or index}")
                report.data.setdefault("bad_read_checks", {})[f"{connector_id}.{name or index}"] = {
                    "method": method,
                    "url_error": reason,
                    "expected_status_valid": expected_status is not None,
                }
                continue
            parsed = urllib.parse.urlparse(url)
            normalized_checks.append(
                {
                    "connector_id": connector_id,
                    "name": name,
                    "method": method,
                    "url": url,
                    "url_label": f"{parsed.scheme}://{parsed.netloc}{parsed.path}",
                    "url_origin": f"{parsed.scheme}://{parsed.netloc}",
                    "expected_status": expected_status,
                    "auth_type": auth_type,
                    "token_env": token_env,
                }
            )
        if normalized_checks:
            runnable.extend(normalized_checks)

    report.data["connector_contract"] = {
        "runnable_check_count": len(runnable),
        "unconfigured": unconfigured,
        "bad_modes": bad_modes,
        "bad_owner": bad_owner,
        "bad_token_env": bad_token_env,
        "bad_checks": bad_checks,
        "missing_approval": missing_approval,
    }
    if unconfigured:
        report.add("BLOCKED", "live_preflight.configured", "Connector live preflight still missing target setup: " + ", ".join(unconfigured))
    else:
        report.add("PASS", "live_preflight.configured", "Required connectors are marked configured for live read preflight")
    if bad_modes:
        report.add("REVISE", "live_preflight.modes", "Live read preflight allows only read_only or approval_required modes: " + ", ".join(bad_modes))
    else:
        report.add("PASS", "live_preflight.modes", "Connector modes are read-only compatible")
    if bad_owner:
        report.add("REVISE", "live_preflight.owner_agents", "Connector owner_agent mismatch: " + ", ".join(bad_owner))
    else:
        report.add("PASS", "live_preflight.owner_agents", "Connector owner agents match the marketing team roles")
    if bad_token_env:
        report.add("REVISE", "live_preflight.token_env", "Connector token_env names are invalid: " + ", ".join(bad_token_env))
    else:
        report.add("PASS", "live_preflight.token_env", "Connector preflight references env names only; values were not read")
    if missing_approval:
        report.add("REVISE", "live_preflight.human_approval", "Human approval gate missing for: " + ", ".join(missing_approval))
    else:
        report.add("PASS", "live_preflight.human_approval", "Every live read preflight requires human approval")
    if bad_checks:
        report.add("REVISE", "live_preflight.read_checks", "Read check(s) must be GET/HEAD, safe URL, and numeric 2xx expected status: " + ", ".join(sorted(set(bad_checks))[:12]))
    elif runnable:
        report.add("PASS", "live_preflight.read_checks", f"{len(runnable)} read-only HTTP check(s) are runnable")
    else:
        report.add("BLOCKED", "live_preflight.read_checks", "No configured read-only HTTP checks are runnable yet")
    return runnable


def _load_env_file(env_file: Path | None, expected_env_file: Path, report: Report) -> tuple[dict[str, str], bool]:
    if env_file is None:
        report.add("BLOCKED", "live_preflight.env_file", f"Pass --env-file {expected_env_file} with read-only connector tokens")
        return {}, False
    expanded = env_file.expanduser()
    expected = expected_env_file.expanduser()
    if not _same_path(expanded, expected):
        report.add("REVISE", "live_preflight.env_file", f"Env file must match the dedicated connector env file: {expected}")
        return {}, False
    symlink = _symlink_component(expanded)
    if symlink is not None:
        if symlink == expanded:
            message = f"Env file path must not be a symlink: {expanded}"
        else:
            message = f"Env file path must not contain symlink components: {expanded} (symlink component: {symlink})"
        report.add("REVISE", "live_preflight.env_file", message)
        return {}, False
    try:
        info = expanded.stat()
    except FileNotFoundError:
        report.add("BLOCKED", "live_preflight.env_file", f"Dedicated connector env file is missing: {expanded}")
        return {}, False
    if not stat.S_ISREG(info.st_mode):
        report.add("REVISE", "live_preflight.env_file", f"Env file path is not a regular file: {expanded}")
        return {}, False
    if info.st_mode & 0o077:
        report.add("REVISE", "live_preflight.env_file_mode", f"Env file must be chmod 600: {expanded}")
        return {}, False
    values: dict[str, str] = {}
    for line in expanded.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        if connector_readiness.ENV_NAME_RE.match(key):
            values[key] = value.strip().strip('"').strip("'")
    report.add("PASS", "live_preflight.env_file_mode", "Dedicated connector env file exists with private mode")
    report.data["env_file"] = str(expanded)
    report.data["env_keys_present"] = sorted(values)
    return values, True


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


def _http_status(check: dict[str, Any], token: str, timeout: float) -> tuple[int, str, str]:
    headers = {"User-Agent": "HermesMarketingConnectorPreflight/1.0"}
    if check.get("auth_type") == "bearer":
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(str(check["url"]), headers=headers, method=str(check["method"]))
    opener = urllib.request.build_opener(_NoRedirectHandler)
    try:
        with opener.open(request, timeout=timeout) as response:
            if str(check["method"]) != "HEAD":
                response.read(1)
            return int(response.status), "", str(response.geturl())
    except urllib.error.HTTPError as exc:
        return int(exc.code), "", str(exc.geturl())
    except Exception as exc:
        return 0, str(exc)[:200], str(check["url"])


def _normalize_http_result(raw: tuple[Any, ...]) -> tuple[int, str, str]:
    status = 0
    error = ""
    final_url = ""
    if raw:
        try:
            status = int(raw[0])
        except (TypeError, ValueError):
            status = 0
    if len(raw) > 1:
        error = str(raw[1] or "")[:200]
    if len(raw) > 2:
        final_url = str(raw[2] or "")
    return status, error, final_url


def _off_target_error(check: dict[str, Any], final_url: str) -> str:
    if not final_url:
        return ""
    parsed = urllib.parse.urlparse(final_url)
    if not parsed.scheme or not parsed.netloc:
        return "final URL is not absolute"
    final_origin = f"{parsed.scheme}://{parsed.netloc}"
    if final_origin != str(check.get("url_origin") or ""):
        return f"final URL origin changed from {check.get('url_origin')} to {final_origin}"
    return ""


def _run_live_checks(
    checks: list[dict[str, Any]],
    env: dict[str, str],
    report: Report,
    *,
    timeout: float,
    http_runner: HttpRunner | None,
) -> bool:
    runner = http_runner or _http_status
    attempted = False
    missing_token_env: list[str] = []
    results: list[dict[str, Any]] = []
    for check in checks:
        token_env = str(check["token_env"])
        token = str(env.get(token_env) or "").strip()
        if check.get("auth_type") == "bearer" and not token:
            missing_token_env.append(token_env)
            continue
        attempted = True
        status, error, final_url = _normalize_http_result(runner(check, token, timeout))
        expected = list(check["expected_status"])
        redirect_error = "redirect response received; connector preflight does not follow or accept redirects" if 300 <= status <= 399 else ""
        target_error = _off_target_error(check, final_url)
        passed = status in expected and not redirect_error and not target_error
        result = {
            "connector_id": check["connector_id"],
            "name": check["name"],
            "method": check["method"],
            "url": check["url_label"],
            "status_code": status,
            "expected_status": expected,
            "passed": passed,
        }
        if final_url:
            result["final_url"] = final_url
        if error:
            result["error"] = error
        if redirect_error:
            result["redirect_error"] = redirect_error
        if target_error:
            result["target_error"] = target_error
        results.append(result)
        if passed:
            report.add("PASS", f"live_preflight.{check['connector_id']}.{check['name']}", "Read-only connector check returned an expected status")
        elif redirect_error or target_error:
            report.add(
                "REVISE",
                f"live_preflight.{check['connector_id']}.{check['name']}",
                redirect_error or target_error,
            )
        elif status == 0:
            report.add("BLOCKED", f"live_preflight.{check['connector_id']}.{check['name']}", f"Read-only connector check could not reach target: {error}")
        else:
            report.add("BLOCKED", f"live_preflight.{check['connector_id']}.{check['name']}", f"Read-only connector check returned HTTP {status}, expected {expected}")
    if missing_token_env:
        report.add("BLOCKED", "live_preflight.tokens", "Missing read-only connector token env(s): " + ", ".join(sorted(set(missing_token_env))))
    elif checks:
        report.add("PASS", "live_preflight.tokens", "Read-only connector token envs are present in the dedicated env file")
    report.data["read_check_results"] = results
    return attempted


def build_connector_live_preflight(
    *,
    preflight_plan: Path | None = None,
    template_path: Path | None = None,
    env_file: Path | None = None,
    expected_env_file: Path = DEFAULT_ENV_FILE,
    enable_live: bool = False,
    allow_localhost: bool = False,
    overwrite: bool = False,
    timeout: float = 10.0,
    http_runner: HttpRunner | None = None,
) -> dict[str, Any]:
    report = Report()
    if template_path is not None:
        expanded_template_path = template_path.expanduser()
        template_status = _write_json_template(expanded_template_path, connector_live_preflight_template_payload(), overwrite=overwrite)
        message = (
            f"Live preflight template already exists at {template_path}; not overwritten"
            if template_status == "existing"
            else f"Wrote no-secret live preflight template to {template_path}"
        )
        report.add("PASS", "templates.live_preflight", message)
        report.data["template_path"] = str(template_path)
        if preflight_plan is None:
            preflight_plan = expanded_template_path
    else:
        report.add("INFO", "templates.live_preflight", "Pass --write-template to create a live read-only preflight template")

    payload = _read_plan(preflight_plan.expanduser() if preflight_plan else None, report)
    runnable: list[dict[str, Any]] = []
    if payload is not None:
        runnable = _validate_plan(payload, report, allow_localhost=allow_localhost)

    if not enable_live:
        report.add("BLOCKED", "live_preflight.enabled", "Live connector read preflight requires explicit --enable-live")
        report.action("After filling the no-secret plan and private env file, rerun with --enable-live --env-file <dedicated env file>.")
        return report.as_dict(live_enabled=False)

    env, env_read = _load_env_file(env_file, expected_env_file, report)
    attempted = False
    if report.status != "REVISE" and runnable:
        attempted = _run_live_checks(runnable, env, report, timeout=timeout, http_runner=http_runner)
    if report.status == "PASS":
        report.add("PASS", "live_preflight.ready", "Read-only live connector preflight passed without mutation")
    return report.as_dict(env_file_read=env_read, live_enabled=True, read_only_http_attempted=attempted)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight-plan", type=Path)
    parser.add_argument("--write-template", type=Path)
    parser.add_argument("--write-default-template", action="store_true")
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--expected-env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--enable-live", action="store_true")
    parser.add_argument("--allow-localhost", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    template_path = args.write_template
    if args.write_default_template:
        template_path = template_path or DEFAULT_PREFLIGHT_TEMPLATE
    try:
        payload = build_connector_live_preflight(
            preflight_plan=args.preflight_plan,
            template_path=template_path,
            env_file=args.env_file,
            expected_env_file=args.expected_env_file,
            enable_live=bool(args.enable_live),
            allow_localhost=bool(args.allow_localhost),
            overwrite=bool(args.overwrite),
            timeout=float(args.timeout),
        )
    except Exception as exc:
        report = Report(status="REVISE")
        report.add("REVISE", "marketing_connector_live_preflight.error", str(exc))
        payload = report.as_dict(live_enabled=bool(args.enable_live))
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"status={payload['status']}")
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe read-only connector live-preflight claim yet.')}")
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
