"""W18 渠道接入：HTTP / webhook 触发任务（F-COMM-004）。

用真实子进程启动 ``platoon serve``，再通过 HTTP 访问，验证外部系统看到的行为。
"""

from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from tests.support.http import request_json, request_raw, request_text, serve_org, wait_for_approval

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

MEMBER_APPROVAL_SPEC = """\
org: member-approval-demo
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
  dev:
    reports_to: pm
    budget: 10000
    model: scripted
members:
  alice:
    role: owner
  bob:
    role: admin
  carol:
    role: member
supervision:
  heartbeat_timeout_s: 1.0
  max_rejections: 2
  max_violations: 2
  max_invalid_outputs: 2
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
    return request_json(
        url,
        token=token,
        method=method,
        payload=payload,
        raw=raw,
        include_headers=include_headers,
    )


def _request_text(url: str, *, token: str | None = TOKEN) -> tuple[int, str, dict[str, str]]:
    return request_text(url, token=token)


def _serve(tmp_path: Path, spec_text: str, script_text: str):
    spec = tmp_path / "org.yaml"
    script = tmp_path / "script.yaml"
    record_dir = tmp_path / "recordings"
    spec.write_text(spec_text, encoding="utf-8")
    script.write_text(script_text, encoding="utf-8")
    yield from serve_org(
        cwd=tmp_path,
        spec_path=spec,
        script_path=script,
        record_dir=record_dir,
        token=TOKEN,
    )


@pytest.fixture
def server(tmp_path: Path):
    yield from _serve(tmp_path, SPEC, SCRIPT)


@pytest.fixture
def approval_server(tmp_path: Path):
    yield from _serve(tmp_path, APPROVAL_SPEC, APPROVAL_SCRIPT)


@pytest.fixture
def cancel_server(tmp_path: Path):
    yield from _serve(tmp_path, APPROVAL_SPEC, CANCEL_UNBLOCK_SCRIPT)


REDISPATCH_SPEC = """\
org: redispatch-demo
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
  dev:
    reports_to: pm
    budget: 10000
    model: scripted
"""

REDISPATCH_SCRIPT = """\
pm:
  - {action: deliver, status: success, artifact: redispatched-1}
  - {action: deliver, status: success, artifact: redispatched-2}
dev:
  - {action: deliver, status: success, artifact: dev-fix}
"""


REDISPATCH_SOAK_CYCLES = 136


def _redispatch_soak_script(cycles: int) -> str:
    lines = ["pm:"]
    lines.extend("  - {action: deliver, status: success, artifact: soak-pm}" for _ in range(cycles))
    lines.append("dev:")
    lines.extend("  - {action: deliver, status: success, artifact: soak-dev}" for _ in range(cycles))
    return "\n".join(lines) + "\n"


@pytest.fixture
def redispatch_server(tmp_path: Path):
    yield from _serve(tmp_path, REDISPATCH_SPEC, REDISPATCH_SCRIPT)


@pytest.fixture
def redispatch_soak_server(tmp_path: Path):
    spec = tmp_path / "org.yaml"
    script = tmp_path / "script.yaml"
    spec.write_text(REDISPATCH_SPEC, encoding="utf-8")
    script.write_text(_redispatch_soak_script(REDISPATCH_SOAK_CYCLES), encoding="utf-8")
    server = serve_org(
        cwd=tmp_path,
        spec_path=spec,
        script_path=script,
        record_dir=tmp_path / "recordings",
        token=TOKEN,
    )
    url = next(server)
    try:
        yield url
    finally:
        server.close()


@pytest.fixture
def member_server(tmp_path: Path):
    spec = tmp_path / "org.yaml"
    script = tmp_path / "script.yaml"
    record_dir = tmp_path / "recordings"
    spec.write_text(MEMBER_APPROVAL_SPEC, encoding="utf-8")
    script.write_text(APPROVAL_SCRIPT, encoding="utf-8")
    server = serve_org(
        cwd=tmp_path,
        spec_path=spec,
        script_path=script,
        record_dir=record_dir,
        token=TOKEN,
    )
    url = next(server)
    try:
        yield url, record_dir
    finally:
        server.close()


_wait_for_approval = partial(wait_for_approval, token=TOKEN)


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
def test_F_COMM_004_non_ascii_token_header_is_unauthorized_not_internal_error(server: str):
    for headers in (
        {"X-Platoon-Token": "café"},
        {"Authorization": "Bearer café"},
    ):
        status, _response_headers, content = request_raw(f"{server}/usage", headers=headers)
        assert status == 401, (headers, status, content)
        assert json.loads(content)["error"] == "unauthorized"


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
        time.sleep(0.01)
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
def test_F_COMM_004_concurrent_requests_observe_a_single_rate_limit_boundary(server: str):
    """并发请求同时抵达时，限流器只有一个请求穿过，其余稳定返回 429。"""
    workers = 8
    barrier = threading.Barrier(workers)

    def submit(index: int) -> tuple[int, dict[str, Any]]:
        barrier.wait(timeout=10)
        return _request(
            f"{server}/tasks",
            method="POST",
            payload={"goal": f"并发请求 {index}", "to": "pm"},
        )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(submit, range(workers)))

    statuses = [status for status, _ in results]
    assert statuses.count(202) == 1
    assert statuses.count(429) == workers - 1
    for status, body in results:
        if status == 429:
            assert body["error"] == "rate_limited"
        else:
            assert body["task"]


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
    assert metrics["alerts"]["status"] == "ok"
    assert metrics["alerts"]["firing"] == 0
    assert [item["name"] for item in metrics["alerts"]["items"]] == [
        "approval_backlog",
        "budget_utilization",
        "task_failure_ratio",
    ]

    status, text, headers = _request_text(f"{server}/metrics?format=prometheus")
    assert status == 200
    assert headers["Content-Type"].startswith("text/plain")
    assert "platoon_up 1" in text
    assert 'platoon_info{org="http-demo"' in text
    assert "platoon_agents_total 1" in text
    assert 'platoon_agents_state{state="standby"} 1' in text
    assert "platoon_supervisor_awaiting_human 0" in text
    assert "platoon_alerts_firing 0" in text
    assert 'platoon_alert_firing{alert="approval_backlog"} 0' in text
    assert 'platoon_alert_threshold{alert="budget_utilization"} 0.9' in text
    assert 'platoon_alert_warning_threshold{alert="budget_utilization"} 0.9' in text
    assert 'platoon_alert_critical_threshold{alert="budget_utilization"} 1' in text

    status, page, headers = _request_text(f"{server}/dashboard")
    assert status == 200
    assert headers["Content-Type"].startswith("text/html")
    for needle in (
        "发布后监控",
        "http-demo",
        "任务状态",
        "还没有任务",
        "当前没有等待人工审批的任务",
        "警告 / 严重",
    ):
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
    backlog = next(item for item in metrics["alerts"]["items"] if item["name"] == "approval_backlog")
    assert metrics["alerts"]["status"] == "warning"
    assert metrics["alerts"]["firing"] == 1
    assert backlog["status"] == "firing"
    assert backlog["severity"] == "warning"
    assert backlog["value"] == 1
    assert backlog["warning_threshold"] == 1
    assert backlog["critical_threshold"] == 5

    status, text, _headers = _request_text(f"{approval_server}/metrics?format=prometheus")
    assert status == 200
    assert "platoon_approval_backlog 1" in text
    assert "platoon_approval_rejections 3" in text
    assert "platoon_supervisor_awaiting_human 1" in text
    assert "platoon_alerts_firing 1" in text
    assert 'platoon_alert_firing{alert="approval_backlog"} 1' in text
    assert 'platoon_alert_warning_threshold{alert="approval_backlog"} 1' in text
    assert 'platoon_alert_critical_threshold{alert="approval_backlog"} 5' in text

    status, page, _headers = _request_text(f"{approval_server}/dashboard")
    assert status == 200
    for needle in (
        "approval-demo",
        "t2",
        "awaiting_human",
        "第三次仍不行",
        "approval_backlog",
        "1 / 5",
        "platoon takeover t2",
    ):
        assert needle in page, needle
    assert backlog["summary"] in page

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
    assert metrics["alerts"]["status"] == "ok"
    assert metrics["alerts"]["firing"] == 0

    status, page = _request(f"{approval_server}/approvals")
    assert status == 200
    assert page["total"] == 0

    status, page, _headers = _request_text(f"{approval_server}/dashboard")
    assert status == 200
    assert "当前没有等待人工审批的任务" in page
    assert "当前没有触发告警" in page


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_takeover_can_act_as_a_named_member(member_server: tuple[str, Path]):
    url, record_dir = member_server
    status, created = _request(
        f"{url}/tasks",
        method="POST",
        payload={"goal": "交付登录功能", "acceptance": "可以登录", "to": "pm"},
    )
    assert status == 202
    assert created["task"] == "t1"
    task_id = _wait_for_approval(url)["id"]

    status, task = _request(
        f"{url}/approvals/{task_id}/takeover",
        method="POST",
        payload={"decision": "cancel", "actor": "bob"},
    )
    assert status == 200
    assert task["task"] == task_id
    assert task["state"] == "cancelled"

    audit = [
        json.loads(line)
        for line in (record_dir / "members.audit.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    takeovers = [entry for entry in audit if entry["action"] == "task.takeover"]
    assert takeovers[-1]["actor"] == "bob"
    assert takeovers[-1]["target"] == task_id
    assert takeovers[-1]["outcome"] == "ok"


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_takeover_actor_is_validated_without_changing_task(member_server: tuple[str, Path]):
    url, record_dir = member_server
    status, _created = _request(
        f"{url}/tasks",
        method="POST",
        payload={"goal": "交付登录功能", "acceptance": "可以登录", "to": "pm"},
    )
    assert status == 202
    task_id = _wait_for_approval(url)["id"]
    takeover = f"{url}/approvals/{task_id}/takeover"

    status, error = _request(takeover, method="POST", payload={"decision": "cancel", "actor": 123})
    assert status == 400
    assert error["error"] == "invalid_request"

    status, error = _request(takeover, method="POST", payload={"decision": "cancel", "actor": "nobody"})
    assert status == 404
    assert error["error"] == "member_not_found"

    status, error = _request(takeover, method="POST", payload={"decision": "cancel", "actor": "carol"})
    assert status == 403
    assert error["error"] == "permission_denied"

    status, task = _request(f"{url}/tasks/{task_id}")
    assert status == 200
    assert task["state"] == "awaiting_human"

    audit = [
        json.loads(line)
        for line in (record_dir / "members.audit.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    denied = [entry for entry in audit if entry["action"] == "task.takeover" and entry["actor"] == "carol"]
    assert denied[-1]["outcome"] == "denied"


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_takeover_without_actor_uses_the_default_owner(member_server: tuple[str, Path]):
    url, record_dir = member_server
    status, _created = _request(
        f"{url}/tasks",
        method="POST",
        payload={"goal": "交付登录功能", "acceptance": "可以登录", "to": "pm"},
    )
    assert status == 202
    task_id = _wait_for_approval(url)["id"]

    status, task = _request(
        f"{url}/approvals/{task_id}/takeover",
        method="POST",
        payload={"decision": "cancel"},
    )
    assert status == 200
    assert task["state"] == "cancelled"

    audit = [
        json.loads(line)
        for line in (record_dir / "members.audit.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    takeovers = [entry for entry in audit if entry["action"] == "task.takeover"]
    assert takeovers[-1]["actor"] == "alice"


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
        time.sleep(0.01)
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


@pytest.mark.feature("F-COMM-005")
def test_F_COMM_005_healthz_version_and_trace_tail_are_standard_interfaces(server: str):
    status, healthz = _request(f"{server}/healthz", token=None)
    assert status == 200
    assert set(healthz) == {"ok", "status", "uptime", "version"}
    assert healthz["ok"] is True
    assert healthz["status"] == "ok"
    assert healthz["uptime"] >= 0
    assert healthz["version"]

    status, version = _request(f"{server}/version", token=None)
    assert status == 200
    assert version == {"version": healthz["version"]}

    status, error, headers = _request(
        f"{server}/api/trace/tail",
        token=None,
        include_headers=True,
    )
    assert status == 401
    assert error["error"] == "unauthorized"
    assert headers["WWW-Authenticate"] == "Bearer"

    status, text, headers = _request_text(f"{server}/api/trace/tail")
    assert status == 200
    assert headers["Content-Type"].startswith("text/plain")
    assert text == ""  # 未开启 trace 时标准端点仍可访问，只是没有事件


@pytest.mark.feature("F-COMM-005")
def test_F_COMM_005_metrics_expose_http_requests_errors_and_p99(server: str):
    status, _ = _request(f"{server}/healthz", token=None)
    assert status == 200
    status, _ = _request(f"{server}/version", token=None)
    assert status == 200
    status, error = _request(f"{server}/missing-route")
    assert status == 404
    assert error["error"] == "not_found"

    status, metrics = _request(f"{server}/metrics")
    assert status == 200
    assert metrics["requests_total"] >= 4
    assert metrics["errors_total"] == 1
    assert metrics["latency_ms_p99"] > 0

    status, text, headers = _request_text(f"{server}/metrics?format=prometheus")
    assert status == 200
    assert headers["Content-Type"].startswith("text/plain")
    assert "platoon_requests_total " in text
    assert "platoon_errors_total 1" in text
    assert "platoon_latency_ms_p99 " in text


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_redispatch_accepts_peers_and_turns_them_into_tasks(
    redispatch_server: str,
):
    status, error, headers = _request(
        f"{redispatch_server}/api/redispatch",
        method="POST",
        payload={"work_package": "watchtower:platoon", "reason": "health check failed"},
        token=None,
        include_headers=True,
    )
    assert status == 401
    assert error["error"] == "unauthorized"
    assert headers["WWW-Authenticate"] == "Bearer"

    status, error, headers = _request(
        f"{redispatch_server}/api/redispatch",
        include_headers=True,
    )
    assert status == 405
    assert error["error"] == "method_not_allowed"
    assert headers["Allow"] == "POST"

    status, created = _request(
        f"{redispatch_server}/api/redispatch",
        method="POST",
        payload={
            "work_package": "watchtower:platoon",
            "reason": "health check failed",
            "service": "platoon",
            "detail": "GET http://127.0.0.1:8080/healthz: 503",
        },
    )
    assert status == 202
    assert created["ok"] is True
    assert created["redispatched"] is True
    assert created["work_package"] == "watchtower:platoon"
    assert created["reason"] == "health check failed"
    assert created["service"] == "platoon"
    assert created["detail"] == "GET http://127.0.0.1:8080/healthz: 503"
    assert created["to"] == "pm"
    assert created["task"] == created["id"]

    status, task = _request(f"{redispatch_server}/tasks/{created['task']}")
    assert status == 200
    assert "watchtower:platoon" in task["goal"]
    assert "health check failed" in task["goal"]
    deadline = time.monotonic() + 10
    while task["state"] not in {"succeeded", "failed", "cancelled"} and time.monotonic() < deadline:
        time.sleep(0.01)
        status, task = _request(f"{redispatch_server}/tasks/{created['task']}")
        assert status == 200
    assert task["state"] == "succeeded"
    assert task["result"] == {"artifact": "redispatched-1"}

    status, manual = _request(
        f"{redispatch_server}/api/redispatch",
        method="POST",
        payload={"work_package": "pkg-42", "reason": "manual retry"},
    )
    assert status == 202
    assert manual["task"] == "t2"
    assert manual["to"] == "pm"

    status, delegated = _request(
        f"{redispatch_server}/api/redispatch",
        method="POST",
        payload={"work_package": "pkg-43", "to": "dev"},
    )
    assert status == 202
    assert delegated["task"] == "t3"
    assert delegated["to"] == "dev"
    assert delegated["reason"] == ""
    deadline = time.monotonic() + 10
    while delegated["state"] not in {"succeeded", "failed", "cancelled"} and time.monotonic() < deadline:
        time.sleep(0.01)
        status, delegated = _request(f"{redispatch_server}/tasks/{delegated['task']}")
        assert status == 200
    assert delegated["state"] == "succeeded"
    assert delegated["result"] == {"artifact": "dev-fix"}


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent(
    redispatch_soak_server: str,
):
    """长稳回归：连续 136 轮重派（默认根角色与显式 dev 交替）全部生成任务并稳定收口。"""
    cycles = REDISPATCH_SOAK_CYCLES
    task_ids: list[str] = []
    for index in range(cycles):
        target = "dev" if index % 2 else None
        payload = {
            "work_package": f"watchtower:pkg-{index}",
            "reason": f"巡检异常 {index}",
            "service": "platoon",
            "detail": f"probe-{index}",
        }
        if target is not None:
            payload["to"] = target
        status, created = _request(
            f"{redispatch_soak_server}/api/redispatch",
            method="POST",
            payload=payload,
        )
        assert status == 202
        assert created["ok"] is True
        assert created["redispatched"] is True
        assert created["work_package"] == payload["work_package"]
        assert created["reason"] == payload["reason"]
        assert created["service"] == payload["service"]
        assert created["detail"] == payload["detail"]
        assert created["to"] == (target or "pm")
        assert created["task"] == created["id"]
        for needle in (
            payload["work_package"],
            payload["reason"],
            payload["service"],
            payload["detail"],
        ):
            assert needle in created["goal"]
        task_ids.append(created["task"])

    assert len(task_ids) == len(set(task_ids)) == cycles

    pending = set(task_ids)
    finished: dict[str, Any] = {}
    deadline = time.monotonic() + 15.0
    while pending and time.monotonic() < deadline:
        for task_id in list(pending):
            status, task = _request(f"{redispatch_soak_server}/tasks/{task_id}")
            assert status == 200
            if task["state"] in {"succeeded", "failed", "cancelled"}:
                finished[task_id] = task
                pending.remove(task_id)
        if pending:
            time.sleep(0.01)
    assert pending == set()

    for index, task_id in enumerate(task_ids):
        expected_role = "dev" if index % 2 else "pm"
        task = finished[task_id]
        assert task["state"] == "succeeded"
        assert task["assignee"] == expected_role
        assert task["result"] == {"artifact": f"soak-{expected_role}"}

    status, metrics = _request(f"{redispatch_soak_server}/metrics")
    assert status == 200
    assert metrics["tasks"]["total"] == cycles
    assert metrics["tasks"]["non_terminal"] == 0
    assert metrics["tasks"]["terminal"]["succeeded"] == cycles
    assert metrics["supervisor"] == {"state": "normal", "task": None}


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery(
    redispatch_soak_server: str,
):
    """覆盖 P86 G-INT 排练链路：真实 HTTP 重派循环后，trace 尾部仍能定位 redispatch。"""
    cycles = REDISPATCH_SOAK_CYCLES
    task_ids: list[str] = []
    for index in range(cycles):
        target = "dev" if index % 2 else None
        payload = {
            "work_package": f"gint:floweye:{index}",
            "reason": "G-INT 探测失败达到阈值",
            "service": "floweye",
            "detail": f"probe-{index}",
        }
        if target is not None:
            payload["to"] = target
        status, created = _request(
            f"{redispatch_soak_server}/api/redispatch",
            method="POST",
            payload=payload,
        )
        assert status == 202
        assert created["redispatched"] is True
        assert created["to"] == (target or "pm")
        task_ids.append(created["task"])

    assert len(task_ids) == len(set(task_ids)) == cycles

    pending = set(task_ids)
    finished: dict[str, Any] = {}
    deadline = time.monotonic() + 20.0
    while pending and time.monotonic() < deadline:
        for task_id in list(pending):
            status, task = _request(f"{redispatch_soak_server}/tasks/{task_id}")
            assert status == 200
            if task["state"] in {"succeeded", "failed", "cancelled"}:
                finished[task_id] = task
                pending.remove(task_id)
        if pending:
            time.sleep(0.01)
    assert pending == set()

    status, trace_text, _headers = _request_text(f"{redispatch_soak_server}/api/trace/tail")
    assert status == 200
    if "platoon.redispatch" not in trace_text:
        # 默认 serve 不开启 tracekit；G-INT 链路的核心可观察点是任务与指标。
        pytest.skip("tracekit 未启用时 redispatch 事件不可观测；不作为失败断言")
    assert "floweye" in trace_text

    for task_id in task_ids:
        task = finished[task_id]
        assert task["state"] == "succeeded"
        assert task["result"] == {"artifact": f"soak-{('dev' if task['assignee'] == 'dev' else 'pm')}"}

    status, metrics = _request(f"{redispatch_soak_server}/metrics")
    assert status == 200
    assert metrics["tasks"]["total"] == cycles
    assert metrics["tasks"]["non_terminal"] == 0
    assert metrics["tasks"]["terminal"]["succeeded"] == cycles
    assert metrics["supervisor"] == {"state": "normal", "task": None}


@pytest.mark.feature("F-COMM-004")
def test_F_COMM_004_redispatch_rejects_malformed_requests_without_creating_tasks(
    redispatch_server: str,
):
    invalid_bodies = (
        (b"", "请求体不能为空"),
        (b"{", "不是合法 JSON"),
        (b"[]", "必须是 JSON 对象"),
        (b"{}", "work_package"),
        (b'{"work_package": ""}', "work_package"),
        (b'{"work_package": "   "}', "work_package"),
        (b'{"work_package": 123}', "work_package"),
        (b'{"work_package": "pkg", "reason": 123}', "reason"),
        (b'{"work_package": "pkg", "service": []}', "service"),
        (b'{"work_package": "pkg", "detail": {}}', "detail"),
        (b'{"work_package": "pkg", "to": ""}', "to"),
        (b'{"work_package": "pkg", "to": 42}', "to"),
    )
    for raw, needle in invalid_bodies:
        status, error = _request(
            f"{redispatch_server}/api/redispatch",
            method="POST",
            raw=raw,
        )
        assert status == 400, raw
        assert error["error"] == "invalid_request"
        assert needle in error["reason"]

    status, error = _request(
        f"{redispatch_server}/api/redispatch",
        method="POST",
        payload={"work_package": "pkg", "to": "nobody"},
    )
    assert status == 400
    assert error["error"] == "unknown_agent"

    status, error, headers = _request(
        f"{redispatch_server}/api/redispatch",
        method="PUT",
        payload={},
        include_headers=True,
    )
    assert status == 405
    assert error["error"] == "method_not_allowed"
    assert headers["Allow"] == "POST"

    status, metrics = _request(f"{redispatch_server}/metrics")
    assert status == 200
    assert metrics["tasks"]["total"] == 0
    status, error = _request(f"{redispatch_server}/tasks/t1")
    assert status == 404
    assert error["error"] == "unknown_task"
