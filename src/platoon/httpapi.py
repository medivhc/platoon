"""HTTP / webhook 渠道（F-COMM-004）。

用标准库实现一个轻量服务：外部系统通过 HTTP 下发任务、查询任务、读取健康状态与
预算用量。默认只监听 ``127.0.0.1``；配置共享令牌后，除 ``/health`` 外的接口都要求
``Authorization: Bearer <token>`` 或 ``X-Platoon-Token: <token>``。

稳定错误码与组织内部一致：``unknown_agent``、``unknown_task``、``rate_limited``；
HTTP 层另外补充 ``invalid_request``、``unauthorized`` 与 ``not_found``。
"""

from __future__ import annotations

import hmac
import html
import json
import logging
import re
import threading
import time
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from . import __version__
from .error_hints import _hint_for
from .errors import (
    ERR_INTERNAL_ERROR,
    ERR_INVALID_REQUEST,
    ERR_METHOD_NOT_ALLOWED,
    ERR_NOT_FOUND,
    ERR_UNAUTHORIZED,
    ERROR_CATALOG,
    PlatoonError,
)
from .org import Org

LOGGER = logging.getLogger("platoon.httpapi")

_MAX_BODY_BYTES = 1 << 20  # 1 MiB
_POST_ROUTES = {"/tasks", "/webhook"}
_GET_ROUTES = {"/health", "/usage", "/budget", "/members", "/approvals", "/metrics", "/dashboard"}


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
        self.started_at = time.monotonic()
        self._httpd = ThreadingHTTPServer((host, port), _handler_class(org, token, self.started_at))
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


def _handler_class(org: Org, token: str | None, started_at: float) -> type[BaseHTTPRequestHandler]:
    class Handler(_ApiHandler):
        pass

    Handler.org = org
    Handler.token = token
    Handler.started_at = started_at
    return Handler


class _ApiHandler(BaseHTTPRequestHandler):
    org: Org
    token: str | None = None
    started_at: float = 0.0
    server_version = f"platoon/{__version__}"
    sys_version = ""

    # ---- 路由 ----------------------------------------------------------
    def do_GET(self) -> None:
        self._handle("GET", self._get)

    def do_POST(self) -> None:
        self._handle("POST", self._post)

    def do_PUT(self) -> None:
        self._handle("PUT", self._unsupported_method)

    def do_PATCH(self) -> None:
        self._handle("PATCH", self._unsupported_method)

    def do_DELETE(self) -> None:
        self._handle("DELETE", self._unsupported_method)

    def do_OPTIONS(self) -> None:
        self._handle("OPTIONS", self._unsupported_method)

    def do_HEAD(self) -> None:
        # HEAD 走同一套错误信封，但不发送响应体；否则会退回
        # BaseHTTPRequestHandler 的 501 HTML，破坏“所有方法都是 JSON 错误”的契约。
        self._handle("HEAD", self._unsupported_method)

    def do_TRACE(self) -> None:
        self._handle("TRACE", self._unsupported_method)

    def do_CONNECT(self) -> None:
        self._handle("CONNECT", self._unsupported_method)

    def _handle(self, method: str, handler: Callable[[], None]) -> None:
        try:
            handler()
        except PlatoonError as exc:
            self._platoon_error(exc)
        except (BrokenPipeError, ConnectionResetError):
            # 客户端提前断开时不再尝试写响应。
            return
        except Exception:
            LOGGER.exception("处理 %s %s 时发生未捕获异常", method, self.path)
            self._error(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                ERR_INTERNAL_ERROR,
                "服务端内部错误，请查看服务日志",
            )

    def _get(self) -> None:
        parsed = urlsplit(self.path)
        path = _normalize_path(parsed.path)
        if path == "/health":
            self._health()
            return
        if path.startswith("/invitations/"):
            if path.endswith("/accept"):
                self._method_not_allowed("POST")
                return
            # 邀请 token 本身就是凭证；接受页无需 Bearer 令牌。
            self._invitation_page(unquote(path.removeprefix("/invitations/")), parsed.query)
            return
        if not self._authorized():
            self._error(HTTPStatus.UNAUTHORIZED, ERR_UNAUTHORIZED, "缺少或无效的访问令牌")
            return
        if path in _POST_ROUTES:
            self._method_not_allowed("POST")
            return
        if _is_approval_takeover(path):
            self._method_not_allowed("POST")
            return
        if path == "/approvals":
            self._approvals()
            return
        if path == "/metrics":
            self._metrics(parsed.query)
            return
        if path == "/dashboard":
            self._dashboard()
            return
        if path == "/usage":
            self._usage(parsed.query)
            return
        if path == "/budget":
            self._usage(parsed.query)
            return
        if path == "/members":
            self._members(parsed.query)
            return
        if path.startswith("/tasks/"):
            self._task(path.removeprefix("/tasks/"))
            return
        self._error(HTTPStatus.NOT_FOUND, ERR_NOT_FOUND, f"未知路由：{path}")

    def _post(self) -> None:
        parsed = urlsplit(self.path)
        path = _normalize_path(parsed.path)
        if path.startswith("/invitations/") and path.endswith("/accept"):
            token = path[len("/invitations/") : -len("/accept")].strip("/")
            self._accept_invitation(unquote(token), parsed.query)
            return
        if not self._authorized():
            self._error(HTTPStatus.UNAUTHORIZED, ERR_UNAUTHORIZED, "缺少或无效的访问令牌")
            return
        if path.startswith("/invitations/") or path in _GET_ROUTES or path.startswith("/tasks/"):
            self._method_not_allowed("GET")
            return
        if _is_approval_takeover(path):
            task_id = unquote(path[len("/approvals/") : -len("/takeover")].strip("/"))
            if not task_id:
                self._error(HTTPStatus.NOT_FOUND, ERR_NOT_FOUND, f"未知路由：{path}")
                return
            payload = self._read_json()
            if payload is None:
                return
            self._takeover(task_id, payload)
            return
        if path not in _POST_ROUTES:
            self._error(HTTPStatus.NOT_FOUND, ERR_NOT_FOUND, f"未知路由：{path}")
            return
        payload = self._read_json()
        if payload is None:
            return
        self._submit(payload)

    def _unsupported_method(self) -> None:
        """未实现的方法也返回稳定 JSON 错误，而不是 BaseHTTPRequestHandler 的 501 HTML。"""
        path = _normalize_path(urlsplit(self.path).path)
        if path.startswith("/invitations/") and path.endswith("/accept"):
            self._method_not_allowed("POST")
            return
        if not self._authorized():
            self._error(HTTPStatus.UNAUTHORIZED, ERR_UNAUTHORIZED, "缺少或无效的访问令牌")
            return
        if _is_approval_takeover(path):
            self._method_not_allowed("POST")
            return
        if path in _GET_ROUTES or path.startswith(("/tasks/", "/invitations/")):
            self._method_not_allowed("GET")
            return
        if path in _POST_ROUTES:
            self._method_not_allowed("POST")
            return
        self._error(HTTPStatus.NOT_FOUND, ERR_NOT_FOUND, f"未知路由：{path}")

    def _method_not_allowed(self, allow: str) -> None:
        self._error(
            HTTPStatus.METHOD_NOT_ALLOWED,
            ERR_METHOD_NOT_ALLOWED,
            f"{self.command} 不支持该路径；请改用 {allow}",
            allow=allow,
        )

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

    def _approvals(self) -> None:
        """列出等待人工接管的任务；每项带 reason 与 actions。"""
        waiting = self.org.approvals()
        self._send_json(
            HTTPStatus.OK,
            {
                "org": self.org.spec.name,
                "total": len(waiting),
                "approvals": waiting,
            },
        )

    def _metrics_payload(self) -> dict[str, Any]:
        uptime = max(time.monotonic() - self.started_at, 0.0)
        return {
            "ok": True,
            "up": 1,
            "org": self.org.spec.name,
            "version": __version__,
            "uptime_seconds": round(uptime, 3),
            **self.org.metrics(),
        }

    def _metrics(self, query: str) -> None:
        """用户可见的监控指标：默认 JSON，``?format=prometheus`` 输出文本格式。"""
        format_name = parse_qs(query).get("format", ["json"])[0].strip().lower()
        if format_name not in {"", "json", "prometheus", "text"}:
            self._error(
                HTTPStatus.BAD_REQUEST,
                ERR_INVALID_REQUEST,
                "format 只支持 json 或 prometheus",
            )
            return
        payload = self._metrics_payload()
        if format_name in {"prometheus", "text"}:
            self._send_text(HTTPStatus.OK, _render_prometheus(payload))
            return
        self._send_json(HTTPStatus.OK, payload)

    def _dashboard(self) -> None:
        """浏览器可读的监控页；令牌模式下与其它接口一样要求 Bearer 令牌。"""
        self._send_html(
            HTTPStatus.OK,
            _render_dashboard_page(self._metrics_payload(), self.org.approvals()),
        )

    def _takeover(self, task_id: str, payload: dict[str, Any]) -> None:
        """通过 HTTP 执行一次人工接管，校验动作与 payload 形状。"""
        actor = payload.get("actor")
        if actor is not None and (not isinstance(actor, str) or not actor.strip()):
            self._error(
                HTTPStatus.BAD_REQUEST,
                ERR_INVALID_REQUEST,
                "actor 必须是非空字符串",
            )
            return
        decision = payload.get("decision")
        if not isinstance(decision, str) or decision not in {"continue", "deliver", "cancel"}:
            self._error(
                HTTPStatus.BAD_REQUEST,
                ERR_INVALID_REQUEST,
                "decision 必须是 continue、deliver 或 cancel",
            )
            return
        body = payload.get("payload")
        if decision in {"continue", "deliver"} and body is None:
            self._error(
                HTTPStatus.BAD_REQUEST,
                ERR_INVALID_REQUEST,
                f"decision {decision} 需要 payload",
            )
            return
        if decision == "continue" and (not isinstance(body, str) or not body.strip()):
            self._error(
                HTTPStatus.BAD_REQUEST,
                ERR_INVALID_REQUEST,
                "continue 的 payload 必须是非空字符串",
            )
            return
        try:
            self.org.takeover(task_id, decision, body, actor=actor)
            snapshot = self.org.task(task_id)
        except PlatoonError as exc:
            self._platoon_error(exc)
            return
        self._send_json(HTTPStatus.OK, {"task": task_id, **snapshot})

    def _task(self, task_id: str) -> None:
        task_id = unquote(task_id)
        try:
            snapshot = self.org.task(task_id)
        except PlatoonError as exc:
            self._platoon_error(exc)
            return
        approval = _approval_detail(self.org, snapshot)
        if approval is not None:
            snapshot = {**snapshot, "approval": approval}
        self._send_json(HTTPStatus.OK, snapshot)

    def _members(self, query: str) -> None:
        params = parse_qs(query)
        role = params.get("role", [None])[0]
        text = params.get("query", [None])[0]
        limit, error = _query_int(params, "limit", minimum=1)
        if error is not None:
            self._error(HTTPStatus.BAD_REQUEST, ERR_INVALID_REQUEST, error)
            return
        offset, error = _query_int(params, "offset", minimum=0, default=0)
        if error is not None:
            self._error(HTTPStatus.BAD_REQUEST, ERR_INVALID_REQUEST, error)
            return
        try:
            detail = self.org.members_page(
                actor=None,
                role=role,
                query=text,
                limit=limit,
                offset=offset or 0,
            )
        except PlatoonError as exc:
            self._platoon_error(exc)
            return
        self._send_json(HTTPStatus.OK, {"org": self.org.spec.name, **detail})

    def _invitation_page(self, token: str, query: str) -> None:
        wants_json = self._wants_json(query)
        try:
            invitation = self.org.invitation(token)
        except PlatoonError as exc:
            if wants_json:
                self._platoon_error(exc)
            else:
                self._send_html(
                    _status_for_code(exc.code),
                    _render_message_page(
                        title="邀请不可用",
                        heading="邀请不可用",
                        message=exc.reason or str(exc),
                        hint="请向组织 owner/admin 索取新的邀请链接。",
                    ),
                )
            return
        if wants_json:
            self._send_json(HTTPStatus.OK, invitation)
            return
        self._send_html(HTTPStatus.OK, _render_invitation_page(invitation, org=self.org.spec.name))

    def _accept_invitation(self, token: str, query: str = "") -> None:
        wants_json = self._wants_json(query)
        actor: str | None = None
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length) if raw_length is not None else 0
        except ValueError:
            self._error(HTTPStatus.BAD_REQUEST, ERR_INVALID_REQUEST, "Content-Length 非法")
            return
        if length < 0 or length > _MAX_BODY_BYTES:
            self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, ERR_INVALID_REQUEST, "请求体超过 1 MiB")
            return
        if length > 0:
            content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            raw = self.rfile.read(length)
            if content_type == "application/json":
                try:
                    payload = json.loads(raw)
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    self._error(HTTPStatus.BAD_REQUEST, ERR_INVALID_REQUEST, f"请求体不是合法 JSON：{exc}")
                    return
                if not isinstance(payload, dict):
                    self._error(HTTPStatus.BAD_REQUEST, ERR_INVALID_REQUEST, "请求体必须是 JSON 对象")
                    return
                candidate = payload.get("actor")
                if candidate is not None and not isinstance(candidate, str):
                    self._error(HTTPStatus.BAD_REQUEST, ERR_INVALID_REQUEST, "actor 必须是字符串")
                    return
                actor = candidate
            elif content_type == "application/x-www-form-urlencoded":
                fields = parse_qs(raw.decode("utf-8", "replace"))
                actor = fields.get("actor", [None])[0]
        try:
            member = self.org.accept_invitation(token, actor=actor or None)
        except PlatoonError as exc:
            if wants_json:
                self._platoon_error(exc)
            else:
                self._send_html(
                    _status_for_code(exc.code),
                    _render_message_page(
                        title="无法接受邀请",
                        heading="无法接受邀请",
                        message=exc.reason or str(exc),
                        hint="如果邀请已过期或被撤销，请联系组织 owner/admin 重新生成邀请。",
                    ),
                )
            return
        if wants_json:
            self._send_json(HTTPStatus.OK, member)
            return
        self._send_redirect(f"/invitations/{token}")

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
        self._send_error(status, exc.to_dict())

    def _error(
        self,
        status: HTTPStatus,
        code: str,
        reason: str,
        *,
        allow: str | None = None,
    ) -> None:
        self._send_error(status, {"error": code, "reason": reason}, allow=allow)

    def _send_error(
        self,
        status: HTTPStatus,
        payload: dict[str, Any],
        *,
        allow: str | None = None,
    ) -> None:
        """统一错误信封：稳定 code、reason、HTTP status，并在可用时附修复建议。"""
        payload = {**payload, "status": int(status)}
        hint = _hint_for(str(payload.get("error", "")), str(payload.get("reason", "")))
        if hint is not None:
            payload["hint"] = hint
        headers: dict[str, str] = {}
        if allow is not None:
            headers["Allow"] = allow
        if status == HTTPStatus.UNAUTHORIZED:
            headers["WWW-Authenticate"] = "Bearer"
        self._send_json(status, payload, headers=headers)

    def _send_json(
        self,
        status: HTTPStatus,
        payload: dict[str, Any],
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        # HEAD 的响应头与错误信封完全一致，但按 HTTP 语义不携带响应体。
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_text(self, status: HTTPStatus, body: str) -> None:
        payload = body.encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _send_html(self, status: HTTPStatus, body: str) -> None:
        payload = body.encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(payload)

    def _send_redirect(self, location: str) -> None:
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _wants_json(self, query: str = "") -> bool:
        if query and parse_qs(query).get("format", [""])[0].lower() == "json":
            return True
        return "application/json" in (self.headers.get("Accept") or "").lower()

    def log_message(self, format: str, *args: Any) -> None:
        # 邀请 token 是凭证，日志里只保留路径形状，避免把 token 写进日志。
        message = re.sub(r"/invitations/[^/\s]+", "/invitations/<redacted>", format % args)
        LOGGER.info("%s - %s", self.address_string(), message)


_STATUS_BY_CODE = {
    spec.code: HTTPStatus(spec.http_status) for spec in ERROR_CATALOG if spec.http_status is not None
}

_INVITATION_STATUS_TEXT = {
    "pending": ("待接受", "邀请有效；接受后即可加入组织。"),
    "accepted": ("已接受", "该邀请已经使用；如果你已经是成员，可以直接使用组织。"),
    "expired": ("已过期", "邀请已超过有效期；请联系邀请人重新生成。"),
    "revoked": ("已撤销", "邀请已被组织管理员撤销；如需加入，请联系邀请人重新生成。"),
}


def _status_for_code(code: str) -> HTTPStatus:
    return _STATUS_BY_CODE.get(code, HTTPStatus.BAD_REQUEST)


def _is_approval_takeover(path: str) -> bool:
    return path.startswith("/approvals/") and path.endswith("/takeover")


def _approval_detail(org: Org, snapshot: dict[str, Any]) -> dict[str, Any] | None:
    """任务处于等待人工接管时，附带 reason 与 actions 供轮询方直接展示。"""
    if snapshot.get("state") != "awaiting_human":
        return None
    task_id = snapshot.get("id")
    for item in org.approvals():
        if item.get("id") == task_id:
            return {"reason": item.get("reason"), "actions": item.get("actions")}
    return None


def _query_int(
    params: dict[str, list[str]],
    name: str,
    *,
    minimum: int,
    default: int | None = None,
) -> tuple[int | None, str | None]:
    raw = params.get(name, [None])[0]
    if raw is None:
        return default, None
    try:
        value = int(raw)
    except ValueError:
        return None, f"{name} 必须是整数"
    if value < minimum:
        if minimum == 1:
            return None, f"{name} 必须是正整数"
        return None, f"{name} 必须是非负整数"
    return value, None


def _metric_label(value: Any) -> str:
    """转义 Prometheus 标签值中的反斜杠、换行与双引号。"""
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _render_prometheus(payload: dict[str, Any]) -> str:
    tasks = payload["tasks"]
    approvals = payload["approvals"]
    agents = payload["agents"]
    budget = payload["budget"]
    supervisor = payload["supervisor"]
    lines = [
        "# HELP platoon_up HTTP 服务是否可用（固定为 1，仅表示本次抓取成功）。",
        "# TYPE platoon_up gauge",
        "platoon_up 1",
        "# HELP platoon_info 组织与版本信息。",
        "# TYPE platoon_info gauge",
        (
            f'platoon_info{{org="{_metric_label(payload["org"])}",'
            f'version="{_metric_label(payload["version"])}"}} 1'
        ),
        "# HELP platoon_uptime_seconds HTTP 服务启动后的秒数。",
        "# TYPE platoon_uptime_seconds gauge",
        f"platoon_uptime_seconds {payload['uptime_seconds']}",
        "# HELP platoon_tasks_total 按状态统计的任务数。",
        "# TYPE platoon_tasks_total gauge",
    ]
    for state, count in tasks["by_state"].items():
        lines.append(f'platoon_tasks_total{{state="{_metric_label(state)}"}} {count}')
    lines += [
        "# HELP platoon_tasks_non_terminal 尚未进入终态的任务数。",
        "# TYPE platoon_tasks_non_terminal gauge",
        f"platoon_tasks_non_terminal {tasks['non_terminal']}",
        "# HELP platoon_tasks_terminal_total 已进入终态的任务数。",
        "# TYPE platoon_tasks_terminal_total gauge",
    ]
    for state, count in tasks["terminal"].items():
        lines.append(f'platoon_tasks_terminal_total{{state="{_metric_label(state)}"}} {count}')
    lines += [
        "# HELP platoon_task_failure_ratio 终态任务中 failed 的比例。",
        "# TYPE platoon_task_failure_ratio gauge",
        f"platoon_task_failure_ratio {tasks['failure_ratio']}",
        "# HELP platoon_approval_backlog 等待人工接管的任务数。",
        "# TYPE platoon_approval_backlog gauge",
        f"platoon_approval_backlog {approvals['pending']}",
        "# HELP platoon_approval_rejections 待审批任务累计打回次数。",
        "# TYPE platoon_approval_rejections gauge",
        f"platoon_approval_rejections {approvals['rejections']}",
        "# HELP platoon_agents_total 组织内角色总数。",
        "# TYPE platoon_agents_total gauge",
        f"platoon_agents_total {agents['total']}",
        "# HELP platoon_agents_state 按生命周期状态统计的角色数。",
        "# TYPE platoon_agents_state gauge",
    ]
    for state, count in agents["by_state"].items():
        lines.append(f'platoon_agents_state{{state="{_metric_label(state)}"}} {count}')
    lines += [
        "# HELP platoon_budget_used 已用预算。",
        "# TYPE platoon_budget_used gauge",
        f"platoon_budget_used {budget['used']}",
        "# HELP platoon_budget_limit 预算上限。",
        "# TYPE platoon_budget_limit gauge",
        f"platoon_budget_limit {budget['limit']}",
        "# HELP platoon_budget_remaining 剩余预算。",
        "# TYPE platoon_budget_remaining gauge",
        f"platoon_budget_remaining {budget['remaining']}",
        "# HELP platoon_budget_utilization 预算利用率（0-1）。",
        "# TYPE platoon_budget_utilization gauge",
        f"platoon_budget_utilization {budget['utilization']}",
        "# HELP platoon_model_calls_total 模型调用次数。",
        "# TYPE platoon_model_calls_total counter",
        f"platoon_model_calls_total {budget['model_calls']}",
        "# HELP platoon_model_cost 模型成本。",
        "# TYPE platoon_model_cost gauge",
        f"platoon_model_cost {budget['model_cost']}",
        "# HELP platoon_spend 显式 spend 总量。",
        "# TYPE platoon_spend gauge",
        f"platoon_spend {budget['spend']}",
        "# HELP platoon_supervisor_awaiting_human 是否有人工审批积压。",
        "# TYPE platoon_supervisor_awaiting_human gauge",
        f"platoon_supervisor_awaiting_human {1 if supervisor.get('state') == 'awaiting_human' else 0}",
    ]
    alerts = payload["alerts"]
    lines += [
        "# HELP platoon_alerts_firing 当前触发的内置告警数量。",
        "# TYPE platoon_alerts_firing gauge",
        f"platoon_alerts_firing {alerts['firing']}",
        "# HELP platoon_alert_firing 单条内置告警是否触发（1 触发，0 正常）。",
        "# TYPE platoon_alert_firing gauge",
        "# HELP platoon_alert_value 单条内置告警的当前值。",
        "# TYPE platoon_alert_value gauge",
        "# HELP platoon_alert_threshold 单条内置告警命中的阈值；未触发时为警告阈值。",
        "# TYPE platoon_alert_threshold gauge",
    ]
    for item in alerts["items"]:
        name = _metric_label(item["name"])
        lines.append(f'platoon_alert_firing{{alert="{name}"}} {1 if item["status"] == "firing" else 0}')
        lines.append(f'platoon_alert_value{{alert="{name}"}} {item["value"]}')
        lines.append(f'platoon_alert_threshold{{alert="{name}"}} {item["threshold"]}')
    return "\n".join(lines) + "\n"


def _render_dashboard_page(payload: dict[str, Any], approvals: list[dict[str, Any]]) -> str:
    tasks = payload["tasks"]
    agents = payload["agents"]
    budget = payload["budget"]
    alerts = payload["alerts"]
    utilization = float(budget["utilization"])
    firing_alerts = [item for item in alerts["items"] if item["status"] == "firing"]
    if firing_alerts:
        alert_rows = "".join(
            "<tr>"
            f"<td>{html.escape(str(item['name']))}</td>"
            f"<td>{'严重' if item['severity'] == 'critical' else '警告'}</td>"
            f"<td>{item['value']}</td>"
            f"<td>{item['threshold']}</td>"
            f"<td>{html.escape(str(item['summary']))}</td>"
            f'<td><a href="{html.escape(str(item["runbook"]))}">排查</a></td>'
            "</tr>"
            for item in firing_alerts
        )
    else:
        alert_rows = '<tr><td colspan="6">当前没有触发告警</td></tr>'
    state_rows = (
        "".join(
            f"<tr><td>{html.escape(str(state))}</td><td>{count}</td></tr>"
            for state, count in tasks["by_state"].items()
        )
        or '<tr><td colspan="2">还没有任务</td></tr>'
    )
    if approvals:
        approval_rows = "".join(
            "<tr>"
            f"<td>{html.escape(str(item.get('id', '')))}</td>"
            f"<td>{html.escape(str(item.get('state', '')))}</td>"
            f"<td>{int(item.get('rejections', 0) or 0)}</td>"
            f"<td>{html.escape(str(item.get('reason', '')))}</td>"
            "</tr>"
            for item in approvals
        )
    else:
        approval_rows = '<tr><td colspan="4">当前没有等待人工审批的任务</td></tr>'
    agent_rows = (
        "".join(
            f"<tr><td>{html.escape(str(state))}</td><td>{count}</td></tr>"
            for state, count in agents["by_state"].items()
        )
        or '<tr><td colspan="2">还没有角色</td></tr>'
    )
    supervisor_state = html.escape(str(payload["supervisor"].get("state")))
    supervisor_task = payload["supervisor"].get("task")
    supervisor_hint = f" · 任务 {html.escape(str(supervisor_task))}" if supervisor_task else ""
    body = f"""
<header>
  <p class="eyebrow">Platoon · 发布后监控</p>
  <h1>{html.escape(str(payload["org"]))}</h1>
  <p class="sub">版本 {html.escape(str(payload["version"]))} · 已运行 {float(payload["uptime_seconds"]):.1f}s
  · <a href="/metrics">JSON 指标</a> · <a href="/metrics?format=prometheus">Prometheus</a></p>
</header>
<section class="cards">
  <div class="metric"><span>任务总数</span><strong>{tasks["total"]}</strong></div>
  <div class="metric"><span>待审批</span><strong>{len(approvals)}</strong></div>
  <div class="metric"><span>活跃角色</span><strong>{agents["by_state"].get("active", 0)}</strong></div>
  <div class="metric"><span>预算利用率</span><strong>{utilization:.0%}</strong></div>
</section>
<section>
  <h2>告警</h2>
  <table><thead><tr><th>告警</th><th>级别</th><th>当前值</th><th>阈值</th><th>摘要</th><th>排查</th></tr></thead>
  <tbody>{alert_rows}</tbody></table>
</section>
<section>
  <h2>任务状态</h2>
  <table><thead><tr><th>状态</th><th>数量</th></tr></thead><tbody>{state_rows}</tbody></table>
</section>
<section>
  <h2>待审批</h2>
  <table><thead><tr><th>任务</th><th>状态</th><th>打回</th><th>原因</th></tr></thead>
  <tbody>{approval_rows}</tbody></table>
</section>
<section class="split">
  <div>
    <h2>预算与用量</h2>
    <table><tbody>
      <tr><td>已用 / 上限</td><td>{budget["used"]} / {budget["limit"]}</td></tr>
      <tr><td>剩余</td><td>{budget["remaining"]}</td></tr>
      <tr><td>利用率</td><td>{utilization:.1%}</td></tr>
      <tr><td>模型调用</td><td>{budget["model_calls"]}</td></tr>
      <tr><td>模型成本</td><td>{budget["model_cost"]}</td></tr>
      <tr><td>显式 spend</td><td>{budget["spend"]}</td></tr>
    </tbody></table>
  </div>
  <div>
    <h2>角色状态</h2>
    <table><tbody>{agent_rows}</tbody></table>
    <p class="hint">监督状态：{supervisor_state}{supervisor_hint}</p>
  </div>
</section>
<footer>页面每 30 秒自动刷新。指标含义、告警线与排查入口见 <code>docs/OPS.md</code>。</footer>
"""
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="30">
<title>{html.escape(str(payload["org"]))} · 监控 · Platoon</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ margin: 0; padding: 2rem 1rem; font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
  background: #f5f6f8; color: #1f2933; }}
main {{ width: min(96vw, 72rem); margin: 0 auto; }}
header {{ margin-bottom: 1.5rem; }}
.eyebrow {{ margin: 0 0 .3rem; color: #52606d; font-size: .8rem; letter-spacing: .08em;
  text-transform: uppercase; }}
h1 {{ margin: 0 0 .35rem; font-size: 2rem; }}
h2 {{ margin: 0 0 .75rem; font-size: 1.1rem; }}
.sub, .hint {{ margin: 0; color: #52606d; font-size: .9rem; line-height: 1.5; }}
a {{ color: #0f62fe; }}
.cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(11rem, 1fr));
  gap: 1rem; margin-bottom: 1.5rem; }}
.metric, section {{ background: #fff; border-radius: .8rem; padding: 1rem 1.2rem;
  box-shadow: 0 6px 24px rgb(15 23 42 / 8%); }}
.metric span {{ display: block; color: #52606d; font-size: .85rem; }}
.metric strong {{ font-size: 1.8rem; }}
section {{ margin-bottom: 1.25rem; }}
.split {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(18rem, 1fr)); gap: 1rem;
  background: transparent; box-shadow: none; padding: 0; }}
.split > div {{ background: #fff; border-radius: .8rem; padding: 1rem 1.2rem;
  box-shadow: 0 6px 24px rgb(15 23 42 / 8%); }}
table {{ width: 100%; border-collapse: collapse; font-size: .92rem; }}
th, td {{ padding: .45rem .5rem; border-bottom: 1px solid #e4e7eb; text-align: left;
  vertical-align: top; }}
th {{ color: #52606d; font-weight: 600; }}
footer {{ margin-top: 1.5rem; color: #52606d; font-size: .85rem; }}
@media (prefers-color-scheme: dark) {{
  body {{ background: #111827; color: #f3f4f6; }}
  .metric, section, .split > div {{ background: #1f2937; box-shadow: none; }}
  th, td {{ border-color: #374151; }}
  th, .sub, .hint, footer, .eyebrow, .metric span {{ color: #9ca3af; }}
  a {{ color: #60a5fa; }}
}}
</style>
</head>
<body><main>{body}</main></body>
</html>
"""


def _render_page(*, title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} · Platoon</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ margin: 0; min-height: 100vh; display: grid; place-items: center;
  font-family: system-ui, -apple-system, "Segoe UI", sans-serif; background: #f5f6f8; color: #1f2933; }}
.card {{ width: min(92vw, 34rem); margin: 2rem; padding: 2rem; border-radius: 1rem;
  background: #fff; box-shadow: 0 12px 40px rgb(15 23 42 / 12%); }}
.eyebrow {{ margin: 0 0 .5rem; color: #52606d; font-size: .8rem;
  letter-spacing: .08em; text-transform: uppercase; }}
h1 {{ margin: 0 0 .75rem; font-size: 1.6rem; }}
.status {{ display: inline-block; margin: 0 0 1.25rem; padding: .35rem .7rem; border-radius: 999px;
  background: #e4e7eb; font-size: .85rem; font-weight: 600; }}
.status.pending {{ background: #e0f2fe; color: #075985; }}
.status.accepted {{ background: #dcfce7; color: #166534; }}
.status.expired {{ background: #fef3c7; color: #92400e; }}
.status.revoked {{ background: #fee2e2; color: #991b1b; }}
dl {{ display: grid; grid-template-columns: 6rem 1fr; gap: .55rem 1rem; margin: 0 0 1.5rem; }}
dt {{ color: #52606d; }}
dd {{ margin: 0; word-break: break-word; }}
button {{ width: 100%; padding: .8rem 1rem; border: 0; border-radius: .6rem;
  background: #0f62fe; color: #fff; font-size: 1rem; font-weight: 600; cursor: pointer; }}
button:hover {{ background: #0043ce; }}
.hint {{ margin: 1rem 0 0; color: #52606d; font-size: .9rem; line-height: 1.5; }}
</style>
</head>
<body><main class="card">{body}</main></body>
</html>
"""


def _render_invitation_page(invitation: dict[str, Any], *, org: str) -> str:
    token = str(invitation["token"])
    status = str(invitation["status"])
    status_text, status_hint = _INVITATION_STATUS_TEXT.get(status, (status, ""))
    rows = [
        ("组织", org),
        ("成员", invitation.get("name")),
        ("角色", invitation.get("role")),
        ("邀请人", invitation.get("invited_by")),
        ("创建时间", invitation.get("created_at")),
        ("过期时间", invitation.get("expires_at") or "永不过期"),
    ]
    if invitation.get("accepted_at"):
        rows.append(("接受时间", invitation["accepted_at"]))
    if invitation.get("revoked_by"):
        rows.append(("撤销人", invitation["revoked_by"]))
    details = "".join(
        f"<dt>{html.escape(label)}</dt><dd>{html.escape(str(value))}</dd>" for label, value in rows
    )
    if status == "pending":
        action = (
            f'<form method="post" action="/invitations/{html.escape(token, quote=True)}/accept">'
            '<button type="submit">接受邀请</button></form>'
        )
    else:
        action = ""
    body = (
        '<p class="eyebrow">Platoon 组织邀请</p>'
        f"<h1>{html.escape(str(invitation.get('name')))}</h1>"
        f'<p class="status {html.escape(status, quote=True)}">{html.escape(status_text)}</p>'
        f"<dl>{details}</dl>{action}"
        f'<p class="hint">{html.escape(status_hint)}</p>'
    )
    return _render_page(title=f"邀请 · {invitation.get('name')}", body=body)


def _render_message_page(*, title: str, heading: str, message: str, hint: str = "") -> str:
    body = f'<p class="eyebrow">Platoon</p><h1>{html.escape(heading)}</h1><p>{html.escape(message)}</p>' + (
        f'<p class="hint">{html.escape(hint)}</p>' if hint else ""
    )
    return _render_page(title=title, body=body)


def _normalize_path(path: str) -> str:
    if len(path) > 1:
        path = path.rstrip("/")
    return path or "/"
