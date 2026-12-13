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

APPROVAL_SPEC = """\
org: approval-demo
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
  dev:
    reports_to: pm
    budget: 10000
    model: scripted
supervision:
  heartbeat_timeout_s: 1.0
  max_rejections: 2
  max_violations: 2
  max_invalid_outputs: 2
"""

APPROVAL_SCRIPT = """\
pm:
  - {action: delegate, to: dev, goal: 实现登录接口, acceptance: 单测通过}
  - {action: wait}
  - {action: reject, reason: 缺少错误处理}
  - {action: wait}
  - {action: reject, reason: 还是不行}
  - {action: wait}
  - {action: reject, reason: 第三次仍不行}
  - {action: wait}
dev:
  - {action: deliver, status: success, artifact: login_v1.py}
  - {action: deliver, status: success, artifact: login_v2.py}
  - {action: deliver, status: success, artifact: login_v3.py}
"""

CANCEL_UNBLOCK_SCRIPT = """\
pm:
  - {action: delegate, to: dev, goal: 实现登录接口, acceptance: 单测通过}
  - {action: wait}
  - {action: reject, reason: 缺少错误处理}
  - {action: wait}
  - {action: reject, reason: 还是不行}
  - {action: wait}
  - {action: reject, reason: 第三次仍不行}
  - {action: wait}
  - {action: deliver, status: failure, reason: 子任务被人工取消}
dev:
  - {action: deliver, status: success, artifact: login_v1.py}
  - {action: deliver, status: success, artifact: login_v2.py}
  - {action: deliver, status: success, artifact: login_v3.py}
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


def _request_text(
    url: str,
    *,
    method: str = "GET",
    token: str | None = TOKEN,
) -> tuple[int, str, dict[str, str]]:
    headers = {}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, method=method, headers=headers)
    try:
        with urlopen(request, timeout=10) as response:
            return response.status, response.read().decode("utf-8"), dict(response.headers)
    except HTTPError as exc:
        return exc.code, exc.read().decode("utf-8"), dict(exc.headers)


def _serve(tmp_path: Path, spec_text: str, script_text: str):
    spec = tmp_path / "org.yaml"
    script = tmp_path / "script.yaml"
    record_dir = tmp_path / "recordings"
    spec.write_text(spec_text, encoding="utf-8")
    script.write_text(script_text, encoding="utf-8")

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


@pytest.fixture
def server(tmp_path: Path):
    yield from _serve(tmp_path, SPEC, SCRIPT)


@pytest.fixture
def approval_server(tmp_path: Path):
    yield from _serve(tmp_path, APPROVAL_SPEC, APPROVAL_SCRIPT)


@pytest.fixture
def cancel_server(tmp_path: Path):
    yield from _serve(tmp_path, APPROVAL_SPEC, CANCEL_UNBLOCK_SCRIPT)


def _wait_for_approval(url: str, *, timeout: float = 10.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, page = _request(f"{url}/approvals")
        assert status == 200
        if page["total"]:
            return page["approvals"][0]
        time.sleep(0.05)
    raise AssertionError("等待审批任务超时")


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
def test_F_COMM_004_approvals_endpoint_lists_waiting_tasks(approval_server: str):
    status, created = _request(
        f"{approval_server}/tasks",
        method="POST",
        payload={"goal": "交付登录功能", "acceptance": "可以登录", "to": "pm"},
    )
    assert status == 202
    assert created["task"] == "t1"

    item = _wait_for_approval(approval_server)
    assert item["id"] == "t2"
    assert item["state"] == "awaiting_human"
    assert "连续打回 3 次" in item["reason"]
    actions = {action["decision"]: action for action in item["actions"]}
    assert set(actions) == {"continue", "deliver", "cancel"}
    assert actions["continue"]["requires_payload"] is True
    assert actions["deliver"]["requires_payload"] is True
    assert actions["cancel"]["requires_payload"] is False

    status, page = _request(f"{approval_server}/approvals")
    assert status == 200
    assert page["org"] == "approval-demo"
    assert page["total"] == 1
    assert page["approvals"][0]["id"] == "t2"

    # 只轮询任务的客户端也能直接看到审批原因与下一步动作。
    status, task = _request(f"{approval_server}/tasks/t2")
    assert status == 200
    assert task["approval"]["reason"] == item["reason"]
    assert task["approval"]["actions"] == item["actions"]


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_takeover_endpoint_validates_and_completes(approval_server: str):
    status, created = _request(
        f"{approval_server}/tasks",
        method="POST",
        payload={"goal": "交付登录功能", "acceptance": "可以登录", "to": "pm"},
    )
    assert status == 202
    root = created["task"]
    task_id = _wait_for_approval(approval_server)["id"]

    status, error, headers = _request(f"{approval_server}/approvals/{task_id}/takeover", include_headers=True)
    assert status == 405
    assert error["error"] == "method_not_allowed"
    assert headers["Allow"] == "POST"

    status, error, headers = _request(
        f"{approval_server}/approvals", method="POST", payload={}, include_headers=True
    )
    assert status == 405
    assert error["error"] == "method_not_allowed"
    assert headers["Allow"] == "GET"

    status, error = _request(f"{approval_server}/approvals", token=None)
    assert status == 401
    assert error["error"] == "unauthorized"

    takeover = f"{approval_server}/approvals/{task_id}/takeover"
    status, error = _request(takeover, method="POST", payload={"decision": "explode"})
    assert status == 400
    assert error["error"] == "invalid_request"
    assert "continue" in error["reason"]

    status, error = _request(takeover, method="POST", payload={"decision": "continue"})
    assert status == 400
    assert error["error"] == "invalid_request"
    assert "payload" in error["reason"]

    status, error = _request(takeover, method="POST", payload={"decision": "deliver", "payload": None})
    assert status == 400
    assert error["error"] == "invalid_request"

    status, error = _request(takeover, method="POST", payload={"decision": "continue", "payload": 123})
    assert status == 400
    assert error["error"] == "invalid_request"

    status, error = _request(
        f"{approval_server}/approvals/t-missing/takeover",
        method="POST",
        payload={"decision": "cancel"},
    )
    assert status == 404
    assert error["error"] == "unknown_task"

    status, error = _request(
        f"{approval_server}/approvals/{root}/takeover",
        method="POST",
        payload={"decision": "cancel"},
    )
    assert status == 400
    assert error["error"] == "invalid_state"

    status, task = _request(
        takeover,
        method="POST",
        payload={"decision": "deliver", "payload": {"artifact": "human.py"}},
    )
    assert status == 200
    assert task["task"] == task_id
    assert task["state"] == "succeeded"
    assert task["result"] == {"artifact": "human.py"}

    status, page = _request(f"{approval_server}/approvals")
    assert status == 200
    assert page["total"] == 0


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_empty_approvals_page_is_explicit(server: str):
    status, page = _request(f"{server}/approvals")
    assert status == 200
    assert page == {"org": "http-demo", "total": 0, "approvals": []}


@pytest.mark.feature("F-COMM-005")
def test_F_COMM_005_metrics_and_dashboard_are_user_visible(server: str):
    status, error = _request(f"{server}/metrics", token=None)
    assert status == 401
    assert error["error"] == "unauthorized"

    status, metrics = _request(f"{server}/metrics")
    assert status == 200
    assert metrics["ok"] is True
    assert metrics["up"] == 1
    assert metrics["org"] == "http-demo"
    assert metrics["version"]
    assert metrics["uptime_seconds"] >= 0
    assert metrics["tasks"] == {
        "total": 0,
        "non_terminal": 0,
        "by_state": {},
        "terminal": {"cancelled": 0, "failed": 0, "succeeded": 0},
        "failure_ratio": 0.0,
    }
    assert metrics["approvals"] == {"pending": 0, "rejections": 0, "task_ids": []}
    assert metrics["agents"] == {"total": 1, "by_state": {"standby": 1}}
    assert metrics["budget"]["limit"] == 1000
    assert metrics["supervisor"] == {"state": "normal", "task": None}

    status, text, headers = _request_text(f"{server}/metrics?format=prometheus")
    assert status == 200
    assert headers["Content-Type"].startswith("text/plain")
    assert "platoon_up 1" in text
    assert 'platoon_info{org="http-demo"' in text
    assert "platoon_agents_total 1" in text
    assert 'platoon_agents_state{state="standby"} 1' in text
    assert "platoon_supervisor_awaiting_human 0" in text

    status, page, headers = _request_text(f"{server}/dashboard")
    assert status == 200
    assert headers["Content-Type"].startswith("text/html")
    for needle in ("发布后监控", "http-demo", "任务状态", "还没有任务", "当前没有等待人工审批的任务"):
        assert needle in page, needle

    status, error = _request(f"{server}/metrics?format=jsonx")
    assert status == 400
    assert error["error"] == "invalid_request"

    status, error, headers = _request(
        f"{server}/metrics",
        method="POST",
        payload={},
        include_headers=True,
    )
    assert status == 405
    assert error["error"] == "method_not_allowed"
    assert headers["Allow"] == "GET"


@pytest.mark.feature("F-COMM-005")
def test_F_COMM_005_approval_backlog_flows_into_metrics_and_dashboard(approval_server: str):
    status, created = _request(
        f"{approval_server}/tasks",
        method="POST",
        payload={"goal": "交付登录功能", "acceptance": "可以登录", "to": "pm"},
    )
    assert status == 202
    assert created["task"] == "t1"
    approval = _wait_for_approval(approval_server)
    assert approval["id"] == "t2"

    status, metrics = _request(f"{approval_server}/metrics")
    assert status == 200
    assert metrics["tasks"]["by_state"]["awaiting_human"] == 1
    assert metrics["approvals"] == {"pending": 1, "rejections": 3, "task_ids": ["t2"]}
    assert metrics["supervisor"] == {"state": "awaiting_human", "task": "t2"}

    status, text, _headers = _request_text(f"{approval_server}/metrics?format=prometheus")
    assert status == 200
    assert "platoon_approval_backlog 1" in text
    assert "platoon_approval_rejections 3" in text
    assert "platoon_supervisor_awaiting_human 1" in text

    status, page, _headers = _request_text(f"{approval_server}/dashboard")
    assert status == 200
    for needle in ("approval-demo", "t2", "awaiting_human", "第三次仍不行"):
        assert needle in page, needle

    status, cancelled = _request(
        f"{approval_server}/approvals/t2/takeover",
        method="POST",
        payload={"decision": "cancel"},
    )
    assert status == 200
    assert cancelled["state"] == "cancelled"

    status, metrics = _request(f"{approval_server}/metrics")
    assert status == 200
    assert metrics["approvals"] == {"pending": 0, "rejections": 0, "task_ids": []}
    assert metrics["tasks"]["by_state"]["cancelled"] == 1
    assert metrics["tasks"]["terminal"]["cancelled"] == 1

    status, page = _request(f"{approval_server}/approvals")
    assert status == 200
    assert page["total"] == 0

    status, page, _headers = _request_text(f"{approval_server}/dashboard")
    assert status == 200
    assert "当前没有等待人工审批的任务" in page


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_approval_routes_require_token(approval_server: str):
    status, error, headers = _request(f"{approval_server}/approvals", token=None, include_headers=True)
    assert status == 401
    assert error["error"] == "unauthorized"
    assert headers["WWW-Authenticate"] == "Bearer"

    status, error = _request(
        f"{approval_server}/approvals/t2/takeover",
        method="POST",
        payload={"decision": "cancel"},
        token="wrong-token",
    )
    assert status == 401
    assert error["error"] == "unauthorized"


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_takeover_rejects_malformed_bodies(approval_server: str):
    takeover = f"{approval_server}/approvals/t2/takeover"
    cases = (
        (b"", "请求体不能为空"),
        (b"{", "不是合法 JSON"),
        (b"[]", "必须是 JSON 对象"),
        (b'{"payload": "continue"}', "decision"),
        (b'{"decision": 1}', "decision"),
        (b'{"decision": "Cancel"}', "decision"),
    )
    for raw, fragment in cases:
        status, error = _request(takeover, method="POST", raw=raw)
        assert status == 400, (raw, status, error)
        assert error["error"] == "invalid_request"
        assert fragment in error["reason"]


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_takeover_rejects_unsupported_methods_with_json_envelope(approval_server: str):
    status, error, headers = _request(f"{approval_server}/approvals", method="PUT", include_headers=True)
    assert status == 405
    assert error["error"] == "method_not_allowed"
    assert headers["Allow"] == "GET"

    status, error, headers = _request(
        f"{approval_server}/approvals/t2/takeover", method="PATCH", include_headers=True
    )
    assert status == 405
    assert error["error"] == "method_not_allowed"
    assert headers["Allow"] == "POST"

    status, error = _request(f"{approval_server}/approvals", method="DELETE", token=None)
    assert status == 401
    assert error["error"] == "unauthorized"

    status, error = _request(f"{approval_server}/unknown", method="DELETE")
    assert status == 404
    assert error["error"] == "not_found"


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_takeover_deliver_wraps_scalar_payload(approval_server: str):
    status, created = _request(
        f"{approval_server}/tasks",
        method="POST",
        payload={"goal": "交付登录功能", "acceptance": "可以登录", "to": "pm"},
    )
    assert status == 202
    assert created["task"] == "t1"
    task_id = _wait_for_approval(approval_server)["id"]

    status, task = _request(
        f"{approval_server}/approvals/{task_id}/takeover",
        method="POST",
        payload={"decision": "deliver", "payload": 42},
    )
    assert status == 200
    assert task["task"] == task_id
    assert task["state"] == "succeeded"
    assert task["result"] == {"value": 42}

    status, refreshed = _request(f"{approval_server}/tasks/{task_id}")
    assert status == 200
    assert refreshed["state"] == "succeeded"
    assert "approval" not in refreshed


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_takeover_cancel_closes_approval(approval_server: str):
    status, created = _request(
        f"{approval_server}/tasks",
        method="POST",
        payload={"goal": "交付登录功能", "acceptance": "可以登录", "to": "pm"},
    )
    assert status == 202
    assert created["task"] == "t1"
    task_id = _wait_for_approval(approval_server)["id"]

    status, task = _request(
        f"{approval_server}/approvals/{task_id}/takeover",
        method="POST",
        payload={"decision": "cancel"},
    )
    assert status == 200
    assert task["task"] == task_id
    assert task["state"] == "cancelled"

    status, page = _request(f"{approval_server}/approvals")
    assert status == 200
    assert page["total"] == 0
    assert page["approvals"] == []


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_takeover_cancel_ignores_optional_payload_and_clears_detail(approval_server: str):
    status, created = _request(
        f"{approval_server}/tasks",
        method="POST",
        payload={"goal": "交付登录功能", "acceptance": "可以登录", "to": "pm"},
    )
    assert status == 202
    assert created["task"] == "t1"
    task_id = _wait_for_approval(approval_server)["id"]
    takeover = f"{approval_server}/approvals/{task_id}/takeover"

    # cancel 的 requires_payload 是 false；显式带 payload 也应被忽略，而不是被拒绝。
    status, task = _request(
        takeover,
        method="POST",
        payload={"decision": "cancel", "payload": {"note": "ignored"}},
    )
    assert status == 200
    assert task["task"] == task_id
    assert task["state"] == "cancelled"

    status, detail = _request(f"{approval_server}/tasks/{task_id}")
    assert status == 200
    assert detail["state"] == "cancelled"
    assert "approval" not in detail

    status, page = _request(f"{approval_server}/approvals")
    assert status == 200
    assert page["total"] == 0

    status, error = _request(takeover, method="POST", payload={"decision": "cancel"})
    assert status == 400
    assert error["error"] == "task_already_ended"


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_takeover_cancel_unblocks_the_parent_task(cancel_server: str):
    status, created = _request(
        f"{cancel_server}/tasks",
        method="POST",
        payload={"goal": "交付登录功能", "acceptance": "可以登录", "to": "pm"},
    )
    assert status == 202
    assert created["task"] == "t1"
    task_id = _wait_for_approval(cancel_server)["id"]

    status, task = _request(
        f"{cancel_server}/approvals/{task_id}/takeover",
        method="POST",
        payload={"decision": "cancel"},
    )
    assert status == 200
    assert task["state"] == "cancelled"

    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        status, root = _request(f"{cancel_server}/tasks/t1")
        assert status == 200
        if root["state"] in {"succeeded", "failed", "cancelled"}:
            break
        time.sleep(0.05)
    assert root["state"] == "failed"
    assert root["failure_reason"] == "子任务被人工取消"


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_takeover_on_terminal_task_reports_already_ended(approval_server: str):
    status, created = _request(
        f"{approval_server}/tasks",
        method="POST",
        payload={"goal": "交付登录功能", "acceptance": "可以登录", "to": "pm"},
    )
    assert status == 202
    assert created["task"] == "t1"
    task_id = _wait_for_approval(approval_server)["id"]
    takeover = f"{approval_server}/approvals/{task_id}/takeover"

    status, task = _request(
        takeover,
        method="POST",
        payload={"decision": "deliver", "payload": {"artifact": "human.py"}},
    )
    assert status == 200
    assert task["state"] == "succeeded"

    status, error = _request(takeover, method="POST", payload={"decision": "cancel"})
    assert status == 400
    assert error["error"] == "task_already_ended"
    assert "已结束" in error["reason"]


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
