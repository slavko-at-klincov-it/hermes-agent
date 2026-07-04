#!/usr/bin/env python3
"""Structured Codex CLI delegation for Hermes Discord/Codex orchestration.

This tool intentionally wraps only the standalone Codex CLI. It does not switch
Hermes' main model provider to ``openai-codex`` and does not use
``codex_app_server``.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from tools.registry import registry
from tools.terminal_tool import check_terminal_requirements, terminal_tool


MAX_CODEX_DELEGATE_TASK_CHARS = 1200
ALLOW_FULL_AUTO_ENV = "HERMES_CODEX_DELEGATE_ALLOW_FULL_AUTO"
CODEX_BRIDGE_URL_ENV = "HERMES_CODEX_BRIDGE_URL"
CODEX_BRIDGE_REQUIRED_ENV = "HERMES_CODEX_BRIDGE_REQUIRED"
CODEX_BRIDGE_TIMEOUT_ENV = "HERMES_CODEX_BRIDGE_TIMEOUT"
DEFAULT_CODEX_BRIDGE_TIMEOUT_SECONDS = 5.0
MAX_CODEX_BRIDGE_TIMEOUT_SECONDS = 600.0
DEFAULT_CODEX_SANDBOX = "workspace-write"
DEFAULT_CODEX_APPROVAL_POLICY = "never"
_LOCAL_BRIDGE_HOSTS = {"127.0.0.1", "::1", "localhost"}
_SUPPORTED_CODEX_SANDBOXES = {"read-only", "workspace-write", "danger-full-access"}
_SUPPORTED_CODEX_APPROVAL_POLICIES = {"untrusted", "on-request", "never"}
_SUPPORTED_REASONING_EFFORTS = {"low", "medium", "high", "xhigh"}
_SAFE_CODEX_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+-]{0,96}$")
_FORBIDDEN_AUTH_FILE_TASK_PATTERNS = (
    re.compile(r"(?:^|[\s`'\"(])(?:[^\s`'\"]*/)?\.codex/auth\.json(?=$|[\s`'\"),.;:!?])", re.IGNORECASE),
    re.compile(r"(?:^|[\s`'\"(])(?:\$CODEX_HOME|\$\{CODEX_HOME\})/auth\.json(?=$|[\s`'\"),.;:!?])", re.IGNORECASE),
    re.compile(r"(?:^|[\s`'\"(])(?:[^\s`'\"]*/)?\.hermes/auth\.json(?=$|[\s`'\"),.;:!?])", re.IGNORECASE),
    re.compile(r"(?:^|[\s`'\"(])(?:\$HERMES_HOME|\$\{HERMES_HOME\})/auth\.json(?=$|[\s`'\"),.;:!?])", re.IGNORECASE),
    re.compile(r"(?:^|[\s`'\"(])(?:[^\s`'\"]*/)?\.hermes/\.env(?=$|[\s`'\"),.;:!?])", re.IGNORECASE),
    re.compile(r"(?:^|[\s`'\"(])(?:\$HERMES_HOME|\$\{HERMES_HOME\})/\.env(?=$|[\s`'\"),.;:!?])", re.IGNORECASE),
    re.compile(r"(?:^|[\s`'\"(])(?:[^\s`'\"]*/)?secrets/[^\s`'\"),.;:!?]*(?=$|[\s`'\"),.;:!?])", re.IGNORECASE),
    re.compile(r"(?:^|[\s`'\"(])(?:\$HERMES_HOME|\$\{HERMES_HOME\})/secrets/[^\s`'\"),.;:!?]*(?=$|[\s`'\"),.;:!?])", re.IGNORECASE),
)
_CODEX_MAIN_ROUTE_ACTION_PATTERNS = (
    re.compile(
        r"\bhermes\s+(?:auth|model|setup)\b[\s\S]{0,120}?\b(?:openai-codex|codex_app_server)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:set|switch|change|configure|route|reroute|enable|select|pin|migrate|move|point|connect|authenticate|reauthenticate|re-authenticate|log\s*in|login)\b"
        r"[\s\S]{0,120}?"
        r"(?:\b(?:model\.provider|provider\s*[:=]\s*['\"]?(?:openai-codex|codex)\b|openai-codex|codex_app_server|model\.openai_runtime|openai_runtime\s*[:=]\s*['\"]?codex_app_server\b)\b|chatgpt\.com/backend-api/codex|/backend-api/codex|/codex-runtime)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:use|make)\b"
        r"[\s\S]{0,80}?"
        r"(?:\b(?:openai-codex|codex_app_server)\b|chatgpt\.com/backend-api/codex|/backend-api/codex|/codex-runtime)"
        r"[\s\S]{0,80}?"
        r"\b(?:main|primary|default|provider|runtime|llm|model)\b",
        re.IGNORECASE,
    ),
)
_CODEX_MAIN_ROUTE_CONFIG_PATTERNS = (
    re.compile(r"\b(?:model\.)?provider\s*[:=]\s*['\"]?(?:openai-codex|codex)\b", re.IGNORECASE),
    re.compile(r"\b(?:model\.)?openai_runtime\s*[:=]\s*['\"]?codex_app_server\b", re.IGNORECASE),
    re.compile(r"\bbase_url\s*[:=]\s*['\"]?(?:https?://)?(?:chatgpt\.com/backend-api/codex|[^\s'\"]*/codex-runtime)\b", re.IGNORECASE),
)
_CODEX_MAIN_ROUTE_NEGATION_RE = re.compile(
    r"(?:\bdo\s+not\b|\bdon't\b|\bnever\b|\bnot\s+to\b|\bmust\s+not\b|\bshould\s+not\b)\s*$",
    re.IGNORECASE,
)
_CODEX_MAIN_ROUTE_DEFENSIVE_CONTEXT_RE = re.compile(
    r"\b(?:reject|forbid|block|prevent|deny|disallow|guard|audit|verifier|verify|detect|warn|revise|"
    r"do\s+not|don't|never|not\s+to|must\s+not|should\s+not)\b",
    re.IGNORECASE,
)
_EXPECTED_MARKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9_.-]{2,127}$")
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_COMMAND_OMITTED = "codex exec <prompt omitted by codex_delegate>"


CODEX_DELEGATE_SCHEMA = {
    "name": "codex_delegate",
    "description": (
        "Delegate one narrow code/repo task through the local Codex Bridge "
        "Gateway when configured, or to the standalone Codex CLI compatibility "
        "path. Keeps Hermes' active LLM provider unchanged; never use this to "
        "switch model.provider to openai-codex."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "task": {
                "type": "string",
                "description": (
                    "One short, concrete Codex task under 1200 characters. Name "
                    "relevant files/tests and tell Codex not to commit unless the "
                    "user explicitly asked. Do not ask Codex to read, print, copy, "
                    "or modify auth/token files such as ~/.codex/auth.json, "
                    "$CODEX_HOME/auth.json, ~/.hermes/auth.json, "
                    "$HERMES_HOME/auth.json, or ~/.hermes/.env."
                ),
            },
            "workdir": {
                "type": "string",
                "description": (
                    "Absolute path to a git worktree or scratch git repo. "
                    "Required; Codex refuses non-git directories."
                ),
            },
            "mode": {
                "type": "string",
                "enum": ["sandboxed", "full_auto"],
                "description": (
                    "sandboxed runs `codex exec`. full_auto runs "
                    "`codex exec --full-auto` only when the operator has set "
                    f"{ALLOW_FULL_AUTO_ENV}=1. Use sandboxed for Qwen-driven "
                    "Discord/CLI calls. Dangerous/yolo modes are not exposed."
                ),
                "default": "sandboxed",
            },
            "expected_marker": {
                "type": "string",
                "description": (
                    "Required exact single-line marker Codex should print on its "
                    "own line only after successful verification. Use short "
                    "uppercase markers such as HERMES_CODEX_OK for Qwen-friendly "
                    "verification, then inspect expected_marker_found."
                ),
            },
            "background": {
                "type": "boolean",
                "description": (
                    "Run Codex in the background for long tasks. The tool enables "
                    "notify_on_complete automatically when true. Pass JSON boolean "
                    "true/false, not string values."
                ),
                "default": False,
            },
            "timeout": {
                "type": "integer",
                "description": "Foreground timeout in seconds. Defaults to 600.",
                "minimum": 1,
                "maximum": 600,
            },
            "allow_dirty": {
                "type": "boolean",
                "description": (
                    "Allow running in a dirty worktree. Default false. Set true "
                    "only after the user explicitly accepts that Codex may mix "
                    "with existing changes. This safety flag requires the JSON "
                    "boolean true; string values such as \"true\" are ignored."
                ),
                "default": False,
            },
            "model": {
                "type": "string",
                "description": (
                    "Optional Codex model override from verified local/offical policy, "
                    "for example gpt-5.5 or gpt-5.4-mini. Omit to use CODEX_HOME config."
                ),
            },
            "reasoning_effort": {
                "type": "string",
                "enum": ["low", "medium", "high", "xhigh"],
                "description": "Optional Codex model_reasoning_effort override.",
            },
            "sandbox": {
                "type": "string",
                "enum": ["read-only", "workspace-write", "danger-full-access"],
                "description": "Codex exec sandbox. Defaults to workspace-write for worker tasks.",
            },
            "approval_policy": {
                "type": "string",
                "enum": ["untrusted", "on-request", "never"],
                "description": "Codex exec approval policy. Defaults to never for non-interactive worker tasks.",
            },
            "resume_session_id": {
                "type": "string",
                "description": (
                    "Optional existing Codex exec session/thread id. When set, the tool "
                    "runs `codex exec resume <id> <prompt>` using only verified resume flags."
                ),
            },
        },
        "required": ["task", "workdir", "expected_marker"],
    },
}


def _json_error(message: str, *, next_action: str | None = None) -> str:
    payload = {"status": "error", "error": message}
    if next_action:
        payload["next_action"] = next_action
    return json.dumps(payload, ensure_ascii=False)


def _bridge_next_action() -> str:
    return (
        f"Start the local Codex Bridge Gateway or unset {CODEX_BRIDGE_URL_ENV}. "
        f"Set {CODEX_BRIDGE_REQUIRED_ENV}=1 only after the bridge service is healthy."
    )


def _configured_bridge_url() -> str:
    return str(os.environ.get(CODEX_BRIDGE_URL_ENV) or "").strip()


def _bridge_url_problem(raw_url: str) -> str:
    if not raw_url:
        return ""
    parsed = urlparse(raw_url)
    if parsed.scheme != "http":
        return "Codex bridge URL must use local http."
    if not parsed.hostname:
        return "Codex bridge URL must include a local host."
    if parsed.hostname.lower() not in _LOCAL_BRIDGE_HOSTS:
        return "Codex bridge URL must point to localhost, 127.0.0.1, or ::1."
    return ""


def _bridge_required() -> bool:
    return _bool_arg(os.environ.get(CODEX_BRIDGE_REQUIRED_ENV), default=False)


def _bridge_timeout() -> float:
    raw = str(os.environ.get(CODEX_BRIDGE_TIMEOUT_ENV) or "").strip()
    if not raw:
        return DEFAULT_CODEX_BRIDGE_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_CODEX_BRIDGE_TIMEOUT_SECONDS
    if value <= 0:
        return DEFAULT_CODEX_BRIDGE_TIMEOUT_SECONDS
    return min(value, MAX_CODEX_BRIDGE_TIMEOUT_SECONDS)


def _read_http_error_body(exc: urllib.error.HTTPError) -> str:
    try:
        return exc.read().decode("utf-8", errors="replace")
    except Exception:
        return ""


def _json_from_bridge_body(body: str) -> str | None:
    try:
        data = json.loads(body)
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    return json.dumps(_omit_codex_command(data), ensure_ascii=False)


def _call_codex_bridge(args: dict, *, task_id: str | None) -> str | None:
    raw_url = _configured_bridge_url()
    if not raw_url:
        return None

    problem = _bridge_url_problem(raw_url)
    if problem:
        return _json_error(problem, next_action=_bridge_next_action())

    endpoint = f"{raw_url.rstrip('/')}/v1/tasks/foreground"
    request_body = json.dumps(
        {"args": args, "task_id": task_id or ""},
        ensure_ascii=False,
    ).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=request_body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=_bridge_timeout()) as response:
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        bridge_payload = _json_from_bridge_body(_read_http_error_body(exc))
        if bridge_payload is not None:
            return bridge_payload
        return _json_error(
            f"Codex bridge returned HTTP {exc.code}",
            next_action=_bridge_next_action(),
        )
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        if not _bridge_required():
            return None
        return _json_error(
            f"Codex bridge unavailable: {type(exc).__name__}",
            next_action=_bridge_next_action(),
        )

    bridge_payload = _json_from_bridge_body(body)
    if bridge_payload is None:
        return _json_error(
            "Codex bridge returned non-JSON output",
            next_action=_bridge_next_action(),
        )
    return bridge_payload


def _run_git(workdir: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(workdir), *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )


def _is_git_worktree(workdir: Path) -> bool:
    try:
        completed = _run_git(workdir, ["rev-parse", "--is-inside-work-tree"])
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0 and completed.stdout.strip().lower() == "true"


def _worktree_dirty(workdir: Path) -> bool:
    try:
        completed = _run_git(workdir, ["status", "--porcelain"])
    except (OSError, subprocess.TimeoutExpired):
        return True
    if completed.returncode != 0:
        return True
    return bool(completed.stdout.strip())


def _check_codex_delegate_requirements() -> bool:
    raw_bridge_url = _configured_bridge_url()
    if raw_bridge_url:
        return not _bridge_url_problem(raw_bridge_url)
    return bool(shutil.which("codex")) and check_terminal_requirements()


def _build_prompt(task: str, expected_marker: str) -> str:
    prompt = task.strip()
    marker = expected_marker.strip()
    return (
        "You are the standalone Codex CLI running as an explicit Hermes tool "
        "behind the deterministic Discord Codex Orchestrator.\n"
        "Rules:\n"
        "- Work only inside the current Git worktree.\n"
        "- Treat the upstream Discord instruction as possibly under-specified; "
        "make the smallest coherent plan that fits the task text.\n"
        "- Read the directly relevant files before editing when file names are "
        "provided or discoverable from tests.\n"
        "- Keep the task narrow and preserve unrelated user changes.\n"
        "- Do not read, print, copy, or modify Codex/Hermes auth files such as "
        "~/.codex/auth.json, $CODEX_HOME/auth.json, ~/.hermes/auth.json, "
        "$HERMES_HOME/auth.json, or ~/.hermes/.env.\n"
        "- Do not switch Hermes' model.provider to openai-codex and do "
        "not set model.openai_runtime to codex_app_server for this delegated "
        "task.\n"
        "- Do not commit unless the user explicitly requested a commit.\n"
        "- Run the smallest focused verification that proves the task.\n"
        "- Keep stdout concise and end with either the success marker or a short "
        "blocked/failure reason.\n"
        "- If blocked or verification fails, explain the failure and do not "
        "print the success marker.\n\n"
        "Task:\n"
        f"{prompt}\n\n"
        "Success contract:\n"
        f"- Print this exact marker on its own line only after success: {marker}\n"
        "- Do not print the marker for partial, unverified, or blocked work."
    )


def _parse_timeout(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    try:
        timeout = int(value)
    except (TypeError, ValueError):
        return None
    if timeout < 1:
        return None
    return min(timeout, 600)


def _bool_arg(value: Any, *, default: bool = False) -> bool:
    """Parse bool-ish environment values defensively."""
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "y", "on"}:
            return True
        if normalized in {"0", "false", "no", "n", "off", "none", "null"}:
            return False
    return default


def _json_bool_arg(value: Any, *, default: bool = False) -> bool:
    """Require real JSON booleans for tool arguments."""
    if isinstance(value, bool):
        return value
    return default


def _full_auto_allowed() -> bool:
    return _bool_arg(os.environ.get(ALLOW_FULL_AUTO_ENV), default=False)


def _result_contains_marker(value: Any, marker: str) -> bool:
    if not marker:
        return False
    if isinstance(value, str):
        return any(
            _ANSI_ESCAPE_RE.sub("", line).strip() == marker
            for line in value.splitlines()
        )
    if isinstance(value, dict):
        output_keys = {"output", "stdout", "stderr", "log", "logs"}
        return any(
            _result_contains_marker(item, marker)
            for key, item in value.items()
            if str(key).lower() in output_keys
        )
    if isinstance(value, (list, tuple)):
        return any(_result_contains_marker(item, marker) for item in value)
    return marker in str(value)


def _omit_codex_command(value: Any) -> Any:
    """Remove full Codex prompt commands from terminal metadata.

    The normal foreground terminal result does not include the command. Approval
    and some failure paths can, and for codex_delegate that command contains the
    entire steering prompt plus the user's task. Keep the status/approval
    metadata, but avoid feeding the full prompt back into a small Qwen context.
    """
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if str(key).lower() == "command":
                result[key] = _COMMAND_OMITTED
            else:
                result[key] = _omit_codex_command(item)
        return result
    if isinstance(value, list):
        return [_omit_codex_command(item) for item in value]
    return value


def _codex_next_action() -> str:
    return (
        "Ask for an absolute Git worktree or use the configured terminal.cwd "
        "only after verifying it exists and is a Git worktree."
    )


def _validate_task_text(task: str) -> str | None:
    if len(task) > MAX_CODEX_DELEGATE_TASK_CHARS:
        return (
            f"task is too long for codex_delegate ({len(task)} chars; "
            f"max {MAX_CODEX_DELEGATE_TASK_CHARS})"
        )
    for pattern in _FORBIDDEN_AUTH_FILE_TASK_PATTERNS:
        if pattern.search(task):
            return (
                "task references a protected auth/token file. Do not delegate "
                "reading, printing, copying, or modifying Codex/Hermes auth files "
                "or secret paths."
            )
    if _requests_codex_as_main_route(task):
        return (
            "task asks Codex to alter or authenticate Hermes' Codex main-provider "
            "route. Keep Codex execution behind the Discord Codex Orchestrator "
            "worker boundary instead of changing Hermes' main provider."
        )
    return None


def _safe_optional_model(value: Any) -> str:
    model = str(value or "").strip()
    if not model:
        return ""
    return model if _SAFE_CODEX_MODEL_RE.match(model) else ""


def _safe_reasoning_effort(value: Any) -> str:
    effort = str(value or "").strip().lower()
    return effort if effort in _SUPPORTED_REASONING_EFFORTS else ""


def _safe_sandbox(value: Any) -> str:
    sandbox = str(value or "").strip()
    return sandbox if sandbox in _SUPPORTED_CODEX_SANDBOXES else DEFAULT_CODEX_SANDBOX


def _safe_approval_policy(value: Any) -> str:
    policy = str(value or "").strip()
    return policy if policy in _SUPPORTED_CODEX_APPROVAL_POLICIES else DEFAULT_CODEX_APPROVAL_POLICY


def _safe_resume_session_id(value: Any) -> str:
    session_id = str(value or "").strip()
    if not session_id:
        return ""
    if re.match(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,160}$", session_id):
        return session_id
    return ""


def build_codex_command(codex_path: str, *, args: dict, workdir: Path, prompt: str, mode: str) -> list[str]:
    """Build a verified Codex CLI argv for new or resumed worker tasks."""
    model = _safe_optional_model(args.get("model"))
    reasoning_effort = _safe_reasoning_effort(args.get("reasoning_effort"))
    resume_session_id = _safe_resume_session_id(args.get("resume_session_id") or args.get("codex_session_id"))
    command = [codex_path]
    approval_policy = _safe_approval_policy(args.get("approval_policy"))
    if approval_policy:
        command.extend(["--ask-for-approval", approval_policy])
    command.append("exec")
    if resume_session_id:
        command.append("resume")
        if model:
            command.extend(["--model", model])
        if reasoning_effort:
            command.extend(["--config", f'model_reasoning_effort="{reasoning_effort}"'])
        command.extend([resume_session_id, prompt])
        return command

    command.extend([
        "--cd",
        str(workdir),
        "--sandbox",
        _safe_sandbox(args.get("sandbox")),
    ])
    if mode == "full_auto":
        command.append("--dangerously-bypass-approvals-and-sandbox")
    if model:
        command.extend(["--model", model])
    if reasoning_effort:
        command.extend(["--config", f'model_reasoning_effort="{reasoning_effort}"'])
    command.append(prompt)
    return command


def _requests_codex_as_main_route(task: str) -> bool:
    for pattern in _CODEX_MAIN_ROUTE_ACTION_PATTERNS:
        for match in pattern.finditer(task):
            prefix = task[max(0, match.start() - 32):match.start()]
            if _CODEX_MAIN_ROUTE_NEGATION_RE.search(prefix):
                continue
            return True
    for pattern in _CODEX_MAIN_ROUTE_CONFIG_PATTERNS:
        for match in pattern.finditer(task):
            context = task[max(0, match.start() - 80): min(len(task), match.end() + 80)]
            if _CODEX_MAIN_ROUTE_DEFENSIVE_CONTEXT_RE.search(context):
                continue
            return True
    return False


def _handle_codex_delegate_impl(args: dict, *, use_bridge: bool, **kw) -> str:
    task = str(args.get("task") or "").strip()
    if not task:
        return _json_error(
            "task is required",
            next_action="Ask for one narrow code/repo task with a concrete success marker.",
        )
    task_error = _validate_task_text(task)
    if task_error:
        if "Codex main-provider route" in task_error:
            next_action = (
                "Keep Codex behind the Discord Codex Orchestrator worker boundary. "
                "Ask for a narrow code/repo task that Codex can execute as a tool, "
                "or run the Codex Orchestrator verifier to repair routing."
            )
        else:
            next_action = (
                "Ask clarify for a smaller code task, safe file context, and an "
                "exact expected_marker. Never inspect auth/token files."
            )
        return _json_error(
            task_error,
            next_action=next_action,
        )

    raw_workdir = str(args.get("workdir") or "").strip()
    if not raw_workdir:
        return _json_error(
            "workdir is required and must point to a git worktree",
            next_action=_codex_next_action(),
        )

    workdir = Path(raw_workdir).expanduser()
    if not workdir.is_absolute():
        return _json_error("workdir must be an absolute path", next_action=_codex_next_action())
    if not workdir.is_dir():
        return _json_error(
            f"workdir does not exist or is not a directory: {workdir}",
            next_action=_codex_next_action(),
        )

    expected_marker = str(args.get("expected_marker") or "").strip()
    if not expected_marker:
        return _json_error(
            "expected_marker is required",
            next_action=(
                "Ask for or choose a short exact marker such as HERMES_CODEX_OK, "
                "then pass it to codex_delegate."
            ),
        )
    if "\n" in expected_marker or "\r" in expected_marker:
        return _json_error(
            "expected_marker must be a single line",
            next_action="Use a short single-line marker such as HERMES_CODEX_OK.",
        )
    if len(expected_marker) > 128:
        return _json_error(
            "expected_marker is too long",
            next_action="Use a short marker under 128 characters.",
        )
    if not _EXPECTED_MARKER_RE.match(expected_marker):
        return _json_error(
            "expected_marker must use uppercase letters, digits, underscore, dot, or hyphen",
            next_action="Use a short uppercase marker such as HERMES_CODEX_OK.",
        )

    if not _is_git_worktree(workdir):
        return _json_error(
            f"workdir is not a git worktree: {workdir}",
            next_action=(
                "Use an existing project checkout or initialize a scratch repo "
                "before delegating to Codex."
            ),
        )

    allow_dirty = args.get("allow_dirty") is True
    if not allow_dirty and _worktree_dirty(workdir):
        return _json_error(
            "workdir has uncommitted or untracked changes. Use a clean scratch "
            "repo/worktree, or set allow_dirty=true only after explicit user approval.",
            next_action=(
                "Ask for explicit approval before allow_dirty=true, or choose a clean "
                "scratch Git worktree."
            ),
        )

    mode = str(args.get("mode") or "sandboxed").strip()
    if mode not in {"sandboxed", "full_auto"}:
        return _json_error(
            "mode must be 'sandboxed' or 'full_auto'",
            next_action="Use mode='sandboxed' unless the user explicitly requested full automation.",
        )
    if mode == "full_auto" and not _full_auto_allowed():
        return _json_error(
            "mode 'full_auto' is disabled for codex_delegate by default",
            next_action=(
                "Use mode='sandboxed' for Qwen-driven work, or have the operator "
                f"set {ALLOW_FULL_AUTO_ENV}=1 before intentionally allowing "
                "Codex CLI full-auto delegation."
            ),
        )

    if use_bridge:
        bridge_result = _call_codex_bridge(args, task_id=kw.get("task_id"))
        if bridge_result is not None:
            return bridge_result

    codex_path = shutil.which("codex")
    if not codex_path:
        return _json_error(
            "Codex CLI not found on PATH",
            next_action=(
                "Report that Codex CLI is unavailable as a tool; do not switch "
                "Hermes model.provider to openai-codex."
            ),
        )

    prompt = _build_prompt(task, expected_marker)
    command_argv = build_codex_command(codex_path, args=args, workdir=workdir, prompt=prompt, mode=mode)
    command = shlex.join(command_argv)
    background = _json_bool_arg(args.get("background"), default=False)

    raw_result = terminal_tool(
        command=command,
        background=background,
        timeout=_parse_timeout(args.get("timeout")) or 600,
        task_id=kw.get("task_id"),
        workdir=str(workdir),
        pty=True,
        notify_on_complete=background,
    )

    try:
        result = json.loads(raw_result)
    except (TypeError, json.JSONDecodeError):
        result = {"output": str(raw_result)}
    result = _omit_codex_command(result)
    if isinstance(result, dict):
        result["codex_delegate"] = {
            "mode": mode,
            "workdir": str(workdir),
            "background": background,
            "pty": True,
            "sandbox": _safe_sandbox(args.get("sandbox")),
            "approval_policy": _safe_approval_policy(args.get("approval_policy")),
            "model": _safe_optional_model(args.get("model")),
            "reasoning_effort": _safe_reasoning_effort(args.get("reasoning_effort")),
            "resume_session_id": _safe_resume_session_id(args.get("resume_session_id") or args.get("codex_session_id")),
            "dirty_worktree_allowed": allow_dirty,
        }
        if expected_marker:
            marker_found = _result_contains_marker(result, expected_marker)
            result["codex_delegate"]["expected_marker"] = expected_marker
            result["codex_delegate"]["expected_marker_found"] = marker_found
            if not marker_found:
                result["codex_delegate"]["next_action"] = (
                    "Do not claim success. Inspect the output, run focused "
                    "verification, or ask for clarification."
                )
        return json.dumps(result, ensure_ascii=False)
    payload = {
        "output": result,
        "codex_delegate": {
            "mode": mode,
            "workdir": str(workdir),
            "background": background,
            "pty": True,
            "sandbox": _safe_sandbox(args.get("sandbox")),
            "approval_policy": _safe_approval_policy(args.get("approval_policy")),
            "model": _safe_optional_model(args.get("model")),
            "reasoning_effort": _safe_reasoning_effort(args.get("reasoning_effort")),
            "resume_session_id": _safe_resume_session_id(args.get("resume_session_id") or args.get("codex_session_id")),
            "dirty_worktree_allowed": allow_dirty,
        },
    }
    if expected_marker:
        marker_found = _result_contains_marker(result, expected_marker)
        payload["codex_delegate"]["expected_marker"] = expected_marker
        payload["codex_delegate"]["expected_marker_found"] = marker_found
        if not marker_found:
            payload["codex_delegate"]["next_action"] = (
                "Do not claim success. Inspect the output, run focused "
                "verification, or ask for clarification."
            )
    return json.dumps(payload, ensure_ascii=False)


def _handle_codex_delegate(args: dict, **kw) -> str:
    return _handle_codex_delegate_impl(args, use_bridge=True, **kw)


def _handle_codex_delegate_local(args: dict, **kw) -> str:
    """Execute locally inside the Codex Bridge Gateway process."""
    return _handle_codex_delegate_impl(args, use_bridge=False, **kw)


def run_codex_delegate(args: dict, **kw) -> str:
    """Public wrapper for deterministic gateway/router Codex delegation."""
    return _handle_codex_delegate(args, **kw)


registry.register(
    name="codex_delegate",
    toolset="codex",
    schema=CODEX_DELEGATE_SCHEMA,
    handler=_handle_codex_delegate,
    check_fn=_check_codex_delegate_requirements,
)
