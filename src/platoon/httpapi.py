"""HTTP / webhook 渠道（F-COMM-004）。

用标准库实现一个轻量服务：外部系统通过 HTTP 下发任务、查询任务、读取健康状态与
预算用量。默认只监听 ``127.0.0.1``；配置共享令牌后，除 ``/health`` 外的接口都要求
``Authorization: Bearer <token>`` 或 ``X-Platoon-Token: <token>``。

稳定错误码与组织内部一致：``unknown_agent``、``unknown_task``、``rate_limited``；
HTTP 层另外补充 ``invalid_request``、``unauthorized`` 与 ``not_found``。
"""

from __future__ import annotations

import hmac
import json
import logging
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from . import __version__
from .errors import (
    ERR_INVALID_REQUEST,
    ERR_NOT_FOUND,
    ERR_RATE_LIMITED,
    ERR_UNAUTHORIZED,
    ERR_UNKNOWN_AGENT,
    ERR_UNKNOWN_TASK,
    PlatoonError,
)
from .org import Org

LOGGER = logging.getLogger("platoon.httpapi")

_MAX_BODY_BYTES = 1 << 20  # 1 MiB
_POST_ROUTES = {"/tasks", "/webhook"}


def create_server(
    org: Org,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    token: str | None = None,
) -> ApiServer:
    """创建一个可启动/停止的 HTTP 服务；``port=0`` 时由系统分配空闲端口。"""
    return ApiServer(org, host=host, port=port, token=token)


class ApiServer:
    """把 ``Org`` 包装成一个线程化的 HTTP 服务。"""

    def __init__(
        self,
        org: Org,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        token: str | None = None,
    ) -> None:
        self.org = org
        self.token = token
        self._httpd = ThreadingHTTPServer((host, port), _handler_class(org, token))
        self._httpd.daemon_threads = True
        self._thread: threading.Thread | None = None

    @property
    def host(self) -> str:
        return str(self._httpd.server_address[0])

    @property
    def port(self) -> int:
        return int(self._httpd.server_address[1])

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> ApiServer:
        """在后台线程启动；测试或嵌入式调用使用。"""
        if self._thread is not None:
            return self

        self._thread = threading.Thread(target=self._httpd.serve_forever, name="platoon-http", daemon=True)
        self._thread.start()
        return self

    def serve_forever(self) -> None:
        """在当前线程阻塞服务；CLI ``serve`` 使用。"""
        self._httpd.serve_forever()

    def stop(self) -> None:
        if self._thread is not None:
            self._httpd.shutdown()
            self._thread.join(timeout=5)
            self._thread = None
        self._httpd.server_close()

    def __enter__(self) -> ApiServer:
        return self.start()

    def __exit__(self, *_exc: object) -> None:
        self.stop()


def _handler_class(org: Org, token: str | None) -> type[BaseHTTPRequestHandler]:
    class Handler(_ApiHandler):
        pass

    Handler.org = org
    Handler.token = token
    return Handler


class _ApiHandler(BaseHTTPRequestHandler):
    org: Org
    token: str | None = None
    server_version = f"platoon/{__version__}"
    sys_version = ""

    # ---- 路由 ----------------------------------------------------------
    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        path = _normalize_path(parsed.path)
        if path == "/health":
            self._health()
            return
        if not self._authorized():
            self._error(HTTPStatus.UNAUTHORIZED, ERR_UNAUTHORIZED, "缺少或无效的访问令牌")
            return
        if path == "/usage":
            self._usage(parsed.query)
            return
        if path == "/budget":
            self._usage(parsed.query)
            return
        if path.startswith("/tasks/"):
            self._task(path.removeprefix("/tasks/"))
            return
        self._error(HTTPStatus.NOT_FOUND, ERR_NOT_FOUND, f"未知路由：{path}")

    def do_POST(self) -> None:
        path = _normalize_path(urlsplit(self.path).path)
        if not self._authorized():
            self._error(HTTPStatus.UNAUTHORIZED, ERR_UNAUTHORIZED, "缺少或无效的访问令牌")
            return
        if path not in _POST_ROUTES:
            self._error(HTTPStatus.NOT_FOUND, ERR_NOT_FOUND, f"未知路由：{path}")
            return
        payload = self._read_json()
        if payload is None:
            return
        self._submit(payload)

    # ---- 接口 ----------------------------------------------------------
    def _health(self) -> None:
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "version": __version__,
                "org": self.org.spec.name,
                "roles": list(self.org.spec.roles),
            },
        )

    def _usage(self, query: str) -> None:
        agent = parse_qs(query).get("agent", [None])[0]
        try:
            detail = self.org.usage(agent)
        except PlatoonError as exc:
            self._platoon_error(exc)
            return
        if agent is None:
            self._send_json(HTTPStatus.OK, {"org": self.org.spec.name, **detail})
        else:
            self._send_json(HTTPStatus.OK, {"org": self.org.spec.name, "agent": agent, **detail})

    def _task(self, task_id: str) -> None:
        task_id = unquote(task_id)
        try:
            snapshot = self.org.task(task_id)
        except PlatoonError as exc:
            self._platoon_error(exc)
            return
        self._send_json(HTTPStatus.OK, snapshot)

    def _submit(self, payload: dict[str, Any]) -> None:
        goal = payload.get("goal")
        to = payload.get("to")
        acceptance = payload.get("acceptance", "")
        if not isinstance(goal, str) or not goal.strip():
            self._error(HTTPStatus.BAD_REQUEST, ERR_INVALID_REQUEST, "goal 必须是非空字符串")
            return
        if not isinstance(to, str) or not to.strip():
            self._error(HTTPStatus.BAD_REQUEST, ERR_INVALID_REQUEST, "to 必须是非空角色名")
            return
        if not isinstance(acceptance, str):
            self._error(HTTPStatus.BAD_REQUEST, ERR_INVALID_REQUEST, "acceptance 必须是字符串")
            return
        try:
            task_id = self.org.submit(goal.strip(), acceptance, to.strip())
            snapshot = self.org.task(task_id)
        except PlatoonError as exc:
            self._platoon_error(exc)
            return
        self._send_json(HTTPStatus.ACCEPTED, {"task": task_id, **snapshot})

    # ---- 请求解析与响应 -------------------------------------------------
    def _read_json(self) -> dict[str, Any] | None:
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length) if raw_length is not None else 0
        except ValueError:
            self._error(HTTPStatus.BAD_REQUEST, ERR_INVALID_REQUEST, "Content-Length 非法")
            return None
        if length <= 0:
            self._error(HTTPStatus.BAD_REQUEST, ERR_INVALID_REQUEST, "请求体不能为空")
            return None
        if length > _MAX_BODY_BYTES:
            self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, ERR_INVALID_REQUEST, "请求体超过 1 MiB")
            return None
        try:
            data = json.loads(self.rfile.read(length))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._error(HTTPStatus.BAD_REQUEST, ERR_INVALID_REQUEST, f"请求体不是合法 JSON：{exc}")
            return None
        if not isinstance(data, dict):
            self._error(HTTPStatus.BAD_REQUEST, ERR_INVALID_REQUEST, "请求体必须是 JSON 对象")
            return None
        return data

    def _authorized(self) -> bool:
        if self.token is None:
            return True
        supplied = self.headers.get("X-Platoon-Token")
        authorization = self.headers.get("Authorization", "")
        if supplied is None and authorization.lower().startswith("bearer "):
            supplied = authorization[7:].strip()
        if supplied is None:
            return False
        return hmac.compare_digest(supplied, self.token)

    def _platoon_error(self, exc: PlatoonError) -> None:
        status = _STATUS_BY_CODE.get(exc.code, HTTPStatus.BAD_REQUEST)
        self._error(status, exc.code, exc.reason or str(exc))

    def _error(self, status: HTTPStatus, code: str, reason: str) -> None:
        self._send_json(status, {"error": code, "reason": reason})

    def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        LOGGER.info("%s - %s", self.address_string(), format % args)


_STATUS_BY_CODE = {
    ERR_INVALID_REQUEST: HTTPStatus.BAD_REQUEST,
    ERR_UNAUTHORIZED: HTTPStatus.UNAUTHORIZED,
    ERR_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ERR_UNKNOWN_AGENT: HTTPStatus.BAD_REQUEST,
    ERR_UNKNOWN_TASK: HTTPStatus.NOT_FOUND,
    ERR_RATE_LIMITED: HTTPStatus.TOO_MANY_REQUESTS,
}


def _normalize_path(path: str) -> str:
    if len(path) > 1:
        path = path.rstrip("/")
    return path or "/"
