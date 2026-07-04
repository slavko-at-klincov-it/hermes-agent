#!/usr/bin/env python3
"""Local Codex Bridge Gateway.

This module is the process boundary between Hermes and Codex CLI execution.
Hermes should call the bridge over a local HTTP endpoint; only this bridge
process invokes the compatibility ``codex_delegate`` local executor.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from tools import codex_delegate_tool

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None  # type: ignore[assignment]


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MAX_REQUEST_BYTES = 64 * 1024
BRIDGE_VERSION = "v1"
_LOCAL_BIND_HOSTS = {"127.0.0.1", "::1", "localhost"}
_FOREGROUND_TASK_LOCK = threading.Lock()
_WORKER_LOCK_FILE_NAME = ".hermes-codex-worker.lock"


def _worker_lock_supported() -> bool:
    return fcntl is not None


def _worker_lock_path() -> Path:
    codex_home = os.environ.get("CODEX_HOME") or str(Path.home() / ".codex")
    return Path(codex_home).expanduser() / _WORKER_LOCK_FILE_NAME


def _bridge_metadata(task_id: str) -> dict[str, Any]:
    return {
        "version": BRIDGE_VERSION,
        "task_id": task_id,
        "executor": "standalone_codex_cli",
        "foreground_tasks_serialized": True,
        "serialization": "nonblocking_process_and_codex_home_file_lock",
        "busy_policy": "reject",
        "worker_lock": "codex_home_file_lock" if _worker_lock_supported() else "process_lock_only",
        "background_tasks_supported": False,
    }


def health_payload() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": BRIDGE_VERSION,
        "foreground_tasks_serialized": True,
        "serialization": "nonblocking_process_and_codex_home_file_lock",
        "busy_policy": "reject",
        "worker_lock": "codex_home_file_lock" if _worker_lock_supported() else "process_lock_only",
        "background_tasks_supported": False,
    }


def _busy_response(task_id: str, reason: str) -> dict[str, Any]:
    return {
        "status": "error",
        "error": f"Codex worker is busy for the shared worker CODEX_HOME ({reason}).",
        "next_action": (
            "Retry after the current Codex task finishes. Do not start a parallel "
            "manual codex exec with the same CODEX_HOME."
        ),
        "codex_bridge_gateway": _bridge_metadata(task_id),
    }


def _lock_error_response(task_id: str, reason: str) -> dict[str, Any]:
    return {
        "status": "error",
        "error": f"Codex worker lock is unavailable: {reason}",
        "next_action": (
            "Repair permissions on the dedicated worker CODEX_HOME, then restart "
            "ai.hermes.codex-bridge and rerun live preflight. Do not read or print "
            "auth files."
        ),
        "codex_bridge_gateway": _bridge_metadata(task_id),
    }


def _acquire_worker_lock(task_id: str):
    if not _FOREGROUND_TASK_LOCK.acquire(blocking=False):
        return None, _busy_response(task_id, "bridge process lock held")
    lock_file = None
    if fcntl is None:
        return lock_file, None
    lock_path = _worker_lock_path()
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_file = lock_path.open("a+", encoding="utf-8")
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        if lock_file is not None:
            lock_file.close()
        _FOREGROUND_TASK_LOCK.release()
        return None, _busy_response(task_id, "CODEX_HOME file lock held")
    except OSError as exc:
        if lock_file is not None:
            lock_file.close()
        _FOREGROUND_TASK_LOCK.release()
        return None, _lock_error_response(task_id, str(exc))
    return lock_file, None


def _release_worker_lock(lock_file) -> None:
    try:
        if lock_file is not None and fcntl is not None:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    finally:
        if lock_file is not None:
            lock_file.close()
        _FOREGROUND_TASK_LOCK.release()


def _json_response(payload: dict[str, Any], *, status: int = 200) -> tuple[int, bytes]:
    return status, json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _json_error(message: str, *, status: int = 400) -> tuple[int, bytes]:
    return _json_response({"status": "error", "error": message}, status=status)


def run_foreground_task(request_payload: dict[str, Any]) -> dict[str, Any]:
    args = request_payload.get("args")
    if not isinstance(args, dict):
        args = {
            key: value
            for key, value in request_payload.items()
            if key not in {"task_id", "bridge"}
        }
    task_id = str(request_payload.get("task_id") or "")
    if args.get("background") is True:
        return {
            "status": "error",
            "error": (
                "Codex Bridge foreground endpoint does not allow background=true "
                "while sharing one worker CODEX_HOME."
            ),
            "next_action": (
                "Use foreground Codex Bridge tasks so OAuth refresh-token rotation "
                "is serialized, or create a separate worker CODEX_HOME for a "
                "deliberate background lane."
            ),
            "codex_bridge_gateway": _bridge_metadata(task_id),
        }

    lock_file, lock_error = _acquire_worker_lock(task_id)
    if lock_error is not None:
        return lock_error
    try:
        raw = codex_delegate_tool._handle_codex_delegate_local(args, task_id=task_id)
    finally:
        _release_worker_lock(lock_file)
    try:
        payload = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        payload = {"output": str(raw)}
    if not isinstance(payload, dict):
        payload = {"output": payload}
    payload["codex_bridge_gateway"] = _bridge_metadata(task_id)
    return payload


class CodexBridgeHandler(BaseHTTPRequestHandler):
    server_version = "HermesCodexBridge/1"

    def _send_json(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
        if self.path == "/health":
            status, body = _json_response(health_payload())
            self._send_json(status, body)
            return
        status, body = _json_error("not found", status=404)
        self._send_json(status, body)

    def do_POST(self) -> None:  # noqa: N802 - stdlib handler API
        if self.path not in {"/v1/tasks", "/v1/tasks/foreground"}:
            status, body = _json_error("not found", status=404)
            self._send_json(status, body)
            return
        raw_length = self.headers.get("Content-Length") or "0"
        try:
            content_length = int(raw_length)
        except ValueError:
            status, body = _json_error("invalid content length", status=400)
            self._send_json(status, body)
            return
        if content_length > MAX_REQUEST_BYTES:
            status, body = _json_error("request too large", status=413)
            self._send_json(status, body)
            return
        body_bytes = self.rfile.read(content_length)
        try:
            request_payload = json.loads(body_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            status, body = _json_error("invalid JSON body", status=400)
            self._send_json(status, body)
            return
        if not isinstance(request_payload, dict):
            status, body = _json_error("JSON body must be an object", status=400)
            self._send_json(status, body)
            return
        payload = run_foreground_task(request_payload)
        status, body = _json_response(payload)
        self._send_json(status, body)

    def log_message(self, format: str, *args: Any) -> None:
        return


def serve(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    if host.lower() not in _LOCAL_BIND_HOSTS:
        raise ValueError("Codex Bridge Gateway must bind only to localhost, 127.0.0.1, or ::1")
    server = ThreadingHTTPServer((host, port), CodexBridgeHandler)
    try:
        server.serve_forever()
    finally:
        server.server_close()


def main() -> int:
    host = os.environ.get("HERMES_CODEX_BRIDGE_HOST", DEFAULT_HOST)
    raw_port = os.environ.get("HERMES_CODEX_BRIDGE_PORT", str(DEFAULT_PORT))
    try:
        port = int(raw_port)
    except ValueError:
        port = DEFAULT_PORT
    try:
        serve(host=host, port=port)
    except KeyboardInterrupt:
        return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
