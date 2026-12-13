"""远程审批 CLI 的轻量 HTTP 客户端（F-CLI-011）。

只依赖标准库，把 ``platoon serve`` 暴露的审批端点封装成两个操作：列出等待人工
接管的任务，以及按决策执行接管。服务端的稳定错误信封会原样转成
``PlatoonError``，并保留服务端给出的 ``hint``，让 CLI 与 HTTP 两个入口的提示
保持一致。
"""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from .errors import PlatoonError

DEFAULT_URL = "http://127.0.0.1:8080"
DEFAULT_TIMEOUT = 10.0

_CONNECT_HINT = (
    "确认 `platoon serve` 已启动，`--url` 指向它的监听地址，并在设置令牌时传入 "
    "`--token` 或 `PLATOON_API_TOKEN`；例如 `platoon serve org.yaml --port 8080`。"
)
_RESPONSE_HINT = "确认 `--url` 指向 platoon serve；若服务日志显示异常，请先查看服务端日志。"


class RemoteError(PlatoonError):
    """远程请求失败；``hint`` 来自服务端错误信封或本地连接诊断。"""

    def __init__(self, code: str, reason: str, *, hint: str | None = None) -> None:
        super().__init__(code, reason=reason)
        self.hint = hint


def _decode(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def _request(
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    token: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> Any:
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(f"{base_url.rstrip('/')}{path}", data=data, method=method, headers=headers)
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except HTTPError as exc:
        body = _decode(exc.read())
        if isinstance(body, dict) and isinstance(body.get("error"), str):
            hint = body.get("hint")
            reason = body.get("reason")
            raise RemoteError(
                str(body["error"]),
                str(reason) if reason else str(body["error"]),
                hint=str(hint) if isinstance(hint, str) else None,
            ) from None
        raise RemoteError(
            "cli_error",
            f"{base_url} 返回 HTTP {exc.code}，响应不是合法的错误信封",
            hint=_RESPONSE_HINT,
        ) from None
    except (URLError, TimeoutError, OSError) as exc:
        detail = getattr(exc, "reason", None) or exc
        raise RemoteError(
            "cli_error",
            f"无法连接 {base_url}：{detail}",
            hint=_CONNECT_HINT,
        ) from None
    body = _decode(raw)
    if body is None:
        raise RemoteError(
            "cli_error",
            f"{base_url} 返回的不是合法 JSON",
            hint=_RESPONSE_HINT,
        )
    return body


def approvals(
    base_url: str,
    *,
    token: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """读取 ``GET /approvals`` 的审批列表。"""
    page = _request(base_url, "/approvals", token=token, timeout=timeout)
    if not isinstance(page, dict):
        raise RemoteError(
            "cli_error",
            f"{base_url}/approvals 返回的 JSON 不是对象",
            hint=_RESPONSE_HINT,
        )
    return page


def takeover(
    base_url: str,
    task_id: str,
    decision: str,
    payload: Any = None,
    *,
    actor: str | None = None,
    token: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """调用 ``POST /approvals/<id>/takeover`` 执行一次人工接管。"""
    body: dict[str, Any] = {"decision": decision}
    if payload is not None:
        body["payload"] = payload
    if actor is not None:
        body["actor"] = actor
    snapshot = _request(
        base_url,
        f"/approvals/{quote(task_id, safe='')}/takeover",
        method="POST",
        payload=body,
        token=token,
        timeout=timeout,
    )
    if not isinstance(snapshot, dict):
        raise RemoteError(
            "cli_error",
            f"{base_url} 返回的任务快照不是 JSON 对象",
            hint=_RESPONSE_HINT,
        )
    return snapshot
