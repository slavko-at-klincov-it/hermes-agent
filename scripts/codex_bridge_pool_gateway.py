#!/usr/bin/env python3
"""Local Codex Bridge Pool Gateway.

This process is the future scheduler in front of multiple Codex Bridge worker
lanes. Each lane must be a separate bridge process with its own CODEX_HOME and
port. The pool never queues work and never shares one CODEX_HOME across
parallel tasks; it forwards to the first available local lane or fails fast
when all lanes are busy/unavailable.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MAX_REQUEST_BYTES = 64 * 1024
POOL_VERSION = "v1"
LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}


@dataclass(frozen=True)
class LaneAttempt:
    lane_url: str
    status: str
    detail: str


def _json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _json_response(payload: dict[str, Any], *, status: int = 200) -> tuple[int, bytes]:
    return status, _json_bytes(payload)


def _json_error(message: str, *, status: int = 400, attempts: list[LaneAttempt] | None = None) -> tuple[int, bytes]:
    payload: dict[str, Any] = {"status": "error", "error": message}
    if attempts:
        payload["lane_attempts"] = [attempt.__dict__ for attempt in attempts]
    return _json_response(payload, status=status)


def _url_problem(raw_url: str) -> str:
    raw_url = raw_url.strip()
    if not raw_url:
        return "lane URL is empty"
    parsed = urlparse(raw_url)
    if parsed.scheme != "http":
        return "lane URL must use local http"
    if parsed.username or parsed.password:
        return "lane URL must not include credentials"
    if not parsed.hostname or parsed.hostname.lower() not in LOCAL_HOSTS:
        return "lane URL must point to localhost, 127.0.0.1, or ::1"
    if parsed.query or parsed.fragment:
        return "lane URL must not include query or fragment"
    try:
        port = parsed.port
    except ValueError:
        return "lane URL contains an invalid port"
    if port is not None and not (1 <= port <= 65535):
        return "lane URL port is out of range"
    return ""


def _validate_lanes(raw_lanes: list[str]) -> tuple[list[str], str]:
    lanes = [lane.strip().rstrip("/") for lane in raw_lanes if lane.strip()]
    if not lanes:
        return [], "at least one worker lane URL is required"
    seen: set[str] = set()
    for lane in lanes:
        problem = _url_problem(lane)
        if problem:
            return [], f"{lane}: {problem}"
        if lane in seen:
            return [], f"duplicate worker lane URL: {lane}"
        seen.add(lane)
    return lanes, ""


def _is_busy_payload(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    text = f"{payload.get('status', '')} {payload.get('error', '')} {payload.get('next_action', '')}".lower()
    return "busy" in text and ("codex" in text or "worker" in text or "lane" in text)


def _decode_json_body(body: bytes) -> dict[str, Any] | None:
    try:
        payload = json.loads(body.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


class CodexBridgePool:
    def __init__(self, lanes: list[str], *, timeout: float) -> None:
        self.lanes = lanes
        self.timeout = timeout

    def health_payload(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "version": POOL_VERSION,
            "scheduler": "first_available_lane_no_queue",
            "worker_lanes": len(self.lanes),
            "busy_policy": "reject_when_all_lanes_busy",
            "worker_isolation": "separate_codex_home_per_lane_required",
            "background_tasks_supported": False,
        }

    def run_foreground_task(self, request_payload: dict[str, Any]) -> dict[str, Any]:
        attempts: list[LaneAttempt] = []
        body = _json_bytes(request_payload)
        for lane in self.lanes:
            endpoint = f"{lane}/v1/tasks/foreground"
            request = urllib.request.Request(
                endpoint,
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    payload = _decode_json_body(response.read())
            except urllib.error.HTTPError as exc:
                payload = _decode_json_body(exc.read())
                if payload is None:
                    attempts.append(LaneAttempt(lane, "error", f"HTTP {exc.code}"))
                    continue
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                attempts.append(LaneAttempt(lane, "unavailable", type(exc).__name__))
                continue

            if payload is None:
                attempts.append(LaneAttempt(lane, "error", "non-JSON response"))
                continue
            if _is_busy_payload(payload):
                attempts.append(LaneAttempt(lane, "busy", str(payload.get("error") or "busy")))
                continue
            payload["codex_bridge_pool"] = {
                "version": POOL_VERSION,
                "selected_lane": lane,
                "scheduler": "first_available_lane_no_queue",
                "lane_attempts": [attempt.__dict__ for attempt in attempts],
            }
            return payload

        return {
            "status": "error",
            "error": "All Codex worker lanes are busy or unavailable.",
            "next_action": (
                "Retry after a lane finishes, start another logged-in worker lane, "
                "or inspect lane health. Do not run parallel tasks in one CODEX_HOME."
            ),
            "codex_bridge_pool": {
                "version": POOL_VERSION,
                "scheduler": "first_available_lane_no_queue",
                "lane_attempts": [attempt.__dict__ for attempt in attempts],
            },
        }


class PoolHandler(BaseHTTPRequestHandler):
    server_version = "HermesCodexBridgePool/1"

    @property
    def pool(self) -> CodexBridgePool:
        return self.server.pool  # type: ignore[attr-defined]

    def _send_json(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
        if self.path == "/health":
            status, body = _json_response(self.pool.health_payload())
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
        status, body = _json_response(self.pool.run_foreground_task(request_payload))
        self._send_json(status, body)

    def log_message(self, format: str, *args: Any) -> None:
        return


def serve(*, host: str, port: int, lanes: list[str], timeout: float) -> None:
    if host.lower() not in LOCAL_HOSTS:
        raise ValueError("Codex Bridge Pool must bind only to localhost, 127.0.0.1, or ::1")
    validated_lanes, problem = _validate_lanes(lanes)
    if problem:
        raise ValueError(problem)
    server = ThreadingHTTPServer((host, port), PoolHandler)
    server.pool = CodexBridgePool(validated_lanes, timeout=timeout)  # type: ignore[attr-defined]
    try:
        server.serve_forever()
    finally:
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--lane", action="append", default=[], help="Local worker lane base URL, e.g. http://127.0.0.1:8766")
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args(argv)
    try:
        serve(host=args.host, port=args.port, lanes=args.lane, timeout=max(args.timeout, 0.1))
    except KeyboardInterrupt:
        return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
