"""W18 渠道接入：HTTP / webhook 触发任务（F-COMM-004）。

用真实子进程启动 ``platoon serve``，再通过 HTTP 访问，验证外部系统看到的行为。
"""

from __future__ import annotations

import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"
TOKEN = "w18-secret"

SPEC = """\
org: http-demo
roles:
  pm:
    reports_to: null
    budget: 1000
    model: scripted
rate_limit:
  max_requests: 1
  window_s: 60
"""

SCRIPT = """\
pm:
  - {action: deliver, status: success, artifact: http-1}
"""

pytestmark = pytest.mark.v2


def _request(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    token: str | None = TOKEN,
    raw: bytes | None = None,
    include_headers: bool = False,
) -> Any:
    data = raw if raw is not None else (json.dumps(payload).encode("utf-8") if payload is not None else None)
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, data=data, method=method, headers=headers)
    try:
        with urlopen(request, timeout=10) as response:
            body = json.loads(response.read())
            if include_headers:
                return response.status, body, dict(response.headers)
            return response.status, body
    except HTTPError as exc:
        body = json.loads(exc.read())
        if include_headers:
            return exc.code, body, dict(exc.headers)
        return exc.code, body


@pytest.fixture
def server(tmp_path: Path):
    spec = tmp_path / "org.yaml"
    script = tmp_path / "script.yaml"
    record_dir = tmp_path / "recordings"
    spec.write_text(SPEC, encoding="utf-8")
    script.write_text(SCRIPT, encoding="utf-8")

    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "platoon",
            "serve",
            str(spec),
            "--script",
            str(script),
            "--record-dir",
            str(record_dir),
            "--port",
            "0",
            "--token",
            TOKEN,
            "--json",
        ],
        cwd=tmp_path,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        assert proc.stdout is not None
        line = _readline(proc.stdout, timeout=20)
        if not line:
            detail = _stderr_when_stopped(proc)
            raise AssertionError(f"HTTP 服务启动失败：{detail}")
        info = json.loads(line)
        assert info["event"] == "listening"
        yield info["url"]
    finally:
        try:
            if proc.poll() is None:
                # Windows 的 Popen.send_signal(SIGINT) 不能可靠地走 Ctrl+C 路径；
                # 清理阶段用 terminate 即可，服务语义由 POSIX CI 覆盖。
                if os.name == "nt":
                    proc.terminate()
                else:
                    proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=10)
        finally:
            # 显式关闭管道，避免解释器退出时触发 ResourceWarning。
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()


def _readline(stream: Any, *, timeout: float) -> str:
    """从管道读一行，带超时；兼容 Windows 上 select 不支持管道的事实。"""
    lines: queue.Queue[str] = queue.Queue(maxsize=1)
    threading.Thread(target=lambda: lines.put(stream.readline()), daemon=True).start()
    try:
        return lines.get(timeout=timeout)
    except queue.Empty:
        return ""


def _stderr_when_stopped(proc: subprocess.Popen[str]) -> str:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    assert proc.stderr is not None
    return proc.stderr.read()


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_health_is_public_and_usage_requires_token(server: str):
    status, health = _request(f"{server}/health", token=None)
    assert status == 200
    assert health["ok"] is True
    assert health["org"] == "http-demo"
    assert health["roles"] == ["pm"]

    status, error = _request(f"{server}/usage", token=None)
    assert status == 401
    assert error["error"] == "unauthorized"

    status, usage = _request(f"{server}/usage")
    assert status == 200
    assert usage["limit"] == 1000
    assert usage["remaining"] == 1000
    assert usage["model_calls"] == 0
    assert usage["spend"] == 0


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_webhook_submits_task_and_task_can_be_queried(server: str):
    status, error = _request(f"{server}/webhook", method="POST", payload={"goal": "x", "to": "nobody"})
    assert status == 400
    assert error["error"] == "unknown_agent"

    status, error = _request(f"{server}/tasks", method="POST", payload={"goal": "", "to": "pm"})
    assert status == 400
    assert error["error"] == "invalid_request"

    status, created = _request(
        f"{server}/tasks",
        method="POST",
        payload={"goal": "通过 HTTP 交付", "acceptance": "返回任务", "to": "pm"},
    )
    assert status == 202
    task_id = created["task"]
    assert created["assignee"] == "pm"

    deadline = time.monotonic() + 10
    task = created
    while task["state"] not in {"succeeded", "failed", "cancelled"} and time.monotonic() < deadline:
        time.sleep(0.05)
        status, task = _request(f"{server}/tasks/{task_id}")
        assert status == 200
    assert task["state"] == "succeeded"
    assert task["result"] == {"artifact": "http-1"}

    status, error = _request(f"{server}/tasks/t-missing")
    assert status == 404
    assert error["error"] == "unknown_task"

    status, usage = _request(f"{server}/usage?agent=pm")
    assert status == 200
    assert usage["agent"] == "pm"
    assert usage["model_calls"] >= 1
    assert usage["used"] == 0


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_rate_limit_returns_429(server: str):
    payload = {"goal": "第一次请求", "to": "pm"}
    status, first = _request(f"{server}/tasks", method="POST", payload=payload)
    assert status == 202
    assert first["task"]

    status, error = _request(f"{server}/tasks", method="POST", payload={"goal": "第二次请求", "to": "pm"})
    assert status == 429
    assert error["error"] == "rate_limited"


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_unknown_route_is_404(server: str):
    status, error = _request(f"{server}/no-such-route")
    assert status == 404
    assert error["error"] == "not_found"


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_error_payload_has_stable_status_and_hint(server: str):
    status, error, headers = _request(f"{server}/usage", token=None, include_headers=True)
    assert status == 401
    assert error["error"] == "unauthorized"
    assert error["status"] == 401
    assert error["reason"]
    assert "Bearer" in error["hint"]
    assert headers["WWW-Authenticate"] == "Bearer"
    assert headers["Cache-Control"] == "no-store"


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_method_not_allowed_is_distinct_from_unknown_route(server: str):
    status, error, headers = _request(f"{server}/tasks", include_headers=True)
    assert status == 405
    assert error["error"] == "method_not_allowed"
    assert error["status"] == 405
    assert headers["Allow"] == "POST"

    status, error, headers = _request(f"{server}/members", method="POST", payload={}, include_headers=True)
    assert status == 405
    assert error["error"] == "method_not_allowed"
    assert headers["Allow"] == "GET"

    status, error, headers = _request(f"{server}/invitations/inv_missing/accept", include_headers=True)
    assert status == 405
    assert error["error"] == "method_not_allowed"
    assert headers["Allow"] == "POST"


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_unhandled_exception_becomes_internal_error_without_traceback():
    from platoon.httpapi import ApiServer

    class _BrokenOrg:
        def members_page(self, **_kwargs: Any) -> dict[str, Any]:
            raise RuntimeError("boom secret")

    with ApiServer(_BrokenOrg(), token=TOKEN) as api:  # type: ignore[arg-type]
        status, error = _request(f"{api.url}/members")

    assert status == 500
    assert error["error"] == "internal_error"
    assert error["status"] == 500
    assert error["hint"]
    assert "boom secret" not in error["reason"]
    assert "Traceback" not in json.dumps(error)


@pytest.mark.feature("F-MEMBER-001")
def test_F_MEMBER_001_members_endpoint_requires_token_and_paginates(server: str):
    status, error = _request(f"{server}/members", token=None)
    assert status == 401
    assert error["error"] == "unauthorized"

    status, page = _request(f"{server}/members?limit=1")
    assert status == 200
    assert page["total"] == 1
    assert page["next_offset"] is None
    assert [item["name"] for item in page["items"]] == ["human"]
