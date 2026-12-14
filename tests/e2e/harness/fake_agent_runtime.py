"""测试替身：按 agent-runtime 的 HTTP 契约返回决策，并写出 tracekit NDJSON。

只依赖标准库，供 e2e 用例在不启动真实 Go 二进制的前提下验证：
组织声明选择外部执行引擎、启动检查、单轮决策、usage 与 trace 索引。
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit


class FakeAgentRuntime:
    """一个最小可用的 agent-runtime HTTP 替身。"""

    def __init__(
        self,
        *,
        token: str = "fake-agent-runtime-token",
        respond: Callable[[str], str] | None = None,
        trace_dir: Path | None = None,
        cost_usd: float = 0.000123,
        fail_turns: bool = False,
        send_trace_id: bool = True,
    ) -> None:
        self.token = token
        self.respond = respond or (lambda _input: '{"action": "wait"}')
        self.trace_dir = Path(trace_dir) if trace_dir is not None else None
        self.cost_usd = cost_usd
        self.fail_turns = fail_turns
        self.send_trace_id = send_trace_id
        self.requests: list[dict[str, Any]] = []
        self._sessions: dict[str, dict[str, Any]] = {}
        self._turns: dict[str, list[dict[str, Any]]] = {}
        self._messages: dict[str, list[dict[str, Any]]] = {}
        self._lock = threading.Lock()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, port = self._server.server_address[:2]
        if isinstance(host, bytes):
            host = host.decode("ascii")
        return f"http://{host}:{port}"

    def __enter__(self) -> FakeAgentRuntime:
        if self.trace_dir is not None:
            self.trace_dir.mkdir(parents=True, exist_ok=True)
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)

    # ---- trace ---------------------------------------------------------
    def _trace(self, trace_id: str, event: str, level: str, **kv: Any) -> None:
        if self.trace_dir is None:
            return
        line = json.dumps(
            {
                "v": 1,
                "trace": trace_id,
                "span": trace_id,
                "event": event,
                "level": level,
                "kv": kv,
            },
            ensure_ascii=False,
        )
        with self._lock:
            path = self.trace_dir / "tracekit-fake.ndjson"
            with path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")

    # ---- HTTP ----------------------------------------------------------
    def _handler(self) -> type[BaseHTTPRequestHandler]:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args: object) -> None:  # 测试输出保持安静
                return

            def do_GET(self) -> None:
                self._dispatch("GET")

            def do_POST(self) -> None:
                self._dispatch("POST")

            def _dispatch(self, method: str) -> None:
                parsed = urlsplit(self.path)
                path = parsed.path
                try:
                    length = int(self.headers.get("Content-Length", "0") or 0)
                except ValueError:
                    length = 0
                raw = self.rfile.read(length) if length else b""
                try:
                    body = json.loads(raw.decode("utf-8")) if raw else {}
                except ValueError:
                    body = {}
                trace_id = f"trace-{len(fake.requests) + 1:04d}"
                status, payload = fake._route(
                    method,
                    path,
                    parse_qs(parsed.query),
                    body,
                    authorization=self.headers.get("Authorization"),
                )
                with fake._lock:
                    fake.requests.append({"method": method, "path": path, "body": body, "status": status})
                fake._trace(
                    trace_id,
                    "api.request",
                    "warn" if status >= 400 else "info",
                    method=method,
                    path=path,
                    status=status,
                )
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                if fake.send_trace_id:
                    self.send_header("X-Trace-Id", trace_id)
                self.end_headers()
                self.wfile.write(data)

        return Handler

    def _route(
        self,
        method: str,
        path: str,
        query: dict[str, list[str]],
        body: dict[str, Any],
        *,
        authorization: str | None,
    ) -> tuple[int, dict[str, Any]]:
        del query
        if authorization != f"Bearer {self.token}":
            return 401, {"error": {"code": "unauthorized", "message": "unauthorized", "retryable": False}}
        if method == "GET" and path == "/v1/healthz":
            return 200, {"status": "ok"}
        if method == "GET" and path == "/v1/version":
            return 200, {"version": "fake", "commit": "fake", "build_date": "fake", "schema_version": 1}
        if method == "POST" and path == "/v1/sessions":
            return self._create_session(body)
        parts = [part for part in path.split("/") if part]
        if len(parts) >= 3 and parts[0] == "v1" and parts[1] == "sessions":
            session_id = parts[2]
            if session_id not in self._sessions:
                return 404, {
                    "error": {
                        "code": "session_not_found",
                        "message": "session not found",
                        "retryable": False,
                    }
                }
            if method == "GET" and len(parts) == 3:
                return 200, self._session_detail(session_id)
            if method == "POST" and len(parts) == 4 and parts[3] == "turns":
                return self._submit_turn(session_id, body)
            if method == "GET" and len(parts) == 4 and parts[3] == "turns":
                return 200, {"turns": self._turns.get(session_id, []), "next_after_seq": 0}
            if method == "GET" and len(parts) == 4 and parts[3] == "messages":
                return 200, {"messages": self._messages.get(session_id, []), "next_after_seq": 0}
        return 404, {"error": {"code": "not_found", "message": "route not found", "retryable": False}}

    def _create_session(self, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        session_id = f"ses_{len(self._sessions) + 1:04d}"
        now = _now()
        session = {
            "id": session_id,
            "title": str(body.get("title", "")),
            "status": "idle",
            "provider": str(body.get("provider", "")),
            "model": str(body.get("model", "")),
            "workspace": str(body.get("workspace", "")),
            "client_id": "default",
            "created_at": now,
            "updated_at": now,
            "usage": {
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "cached_tokens": 0,
                "reasoning_tokens": 0,
                "total_tokens": 0,
                "cost_usd": 0.0,
            },
        }
        if body.get("system_prompt"):
            session["system_prompt"] = str(body["system_prompt"])
        self._sessions[session_id] = session
        self._turns[session_id] = []
        self._messages[session_id] = []
        self._trace("trace-session", "session.create", "info", session=session_id)
        return 201, session

    def _submit_turn(self, session_id: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        text = str(body.get("input", ""))
        turn_id = f"turn_{len(self._turns[session_id]) + 1:04d}"
        now = _now()
        status = "failed" if self.fail_turns else "completed"
        turn = {
            "id": turn_id,
            "session_id": session_id,
            "seq": len(self._turns[session_id]) + 1,
            "status": status,
            "input": text,
            "finish_reason": "error" if self.fail_turns else "stop",
            "queued_at": now,
            "started_at": now,
            "finished_at": now,
        }
        if self.fail_turns:
            turn["error_code"] = "provider_error"
            turn["error_message"] = "引擎在产生决策时失败"
        else:
            output = self.respond(text)
            self._messages[session_id].append(
                {
                    "id": f"msg_{turn_id}",
                    "session_id": session_id,
                    "turn_id": turn_id,
                    "seq": len(self._messages[session_id]) + 1,
                    "role": "assistant",
                    "content": output,
                    "created_at": now,
                }
            )
        self._turns[session_id].append(turn)
        usage = self._sessions[session_id]["usage"]
        usage["cost_usd"] = float(usage["cost_usd"]) + self.cost_usd
        self._trace("trace-turn", "engine.turn.start", "info", session=session_id, turn=turn_id)
        self._trace("trace-turn", "turn.finish", "info", turn=turn_id, status=status)
        return 202, {"turn_id": turn_id, "status": "queued", "queue_position": 0}

    def _session_detail(self, session_id: str) -> dict[str, Any]:
        return self._sessions[session_id]


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
