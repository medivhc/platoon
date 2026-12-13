"""审批 / 回放 HTTP API 的请求与响应契约快照。

契约分三层：

1. ``http_api_snapshot.json`` 记录每个端点的请求/响应 schema 与字段枚举；
2. 确定性假组织把成功、错误路径逐条回放到内嵌 HTTP 服务上并校验快照；
3. 真实组织的审批 → 接管 → 导出录制 → 回放流程复用同一份 task schema，
   证明快照不是照着假数据写出来的。

这些用例不启动子进程，也不依赖真实网络；真实 HTTP 行为仍由
``tests/cli/test_http_api.py`` 覆盖。
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

from platoon.api import replay
from platoon.errors import CONTRACT_ERROR_CODES, ERROR_SPECS, TASK_STATES, http_status_for
from platoon.membership import _INVITATION_STATUSES, MEMBER_ROLES
from platoon.org import _APPROVAL_ACTIONS
from tests.contract.conftest import INVITATION_TOKEN
from tests.contract.schema_support import SNAPSHOT_PATH, Case, Snapshot, request_json, request_view

SNAPSHOT = Snapshot.load()

SUCCESS_CASES: tuple[Case, ...] = (
    Case("health", "GET", "/health", 200, endpoint="GET /health", token=None, request_in="query"),
    Case("usage-total", "GET", "/usage", 200, endpoint="GET /usage", request_in="query"),
    Case("usage-agent", "GET", "/usage?agent=pm", 200, endpoint="GET /usage", request_in="query"),
    Case("budget-alias", "GET", "/budget", 200, endpoint="GET /budget", request_in="query"),
    Case("members-page", "GET", "/members?limit=2", 200, endpoint="GET /members", request_in="query"),
    Case(
        "submit-task",
        "POST",
        "/tasks",
        202,
        endpoint="POST /tasks",
        payload={"goal": "通过契约测试交付", "acceptance": "结构与枚举稳定", "to": "pm"},
    ),
    Case(
        "webhook-submit",
        "POST",
        "/webhook",
        202,
        endpoint="POST /webhook",
        payload={"goal": "webhook 契约", "to": "dev"},
    ),
    Case(
        "task-running",
        "GET",
        "/tasks/t-running",
        200,
        endpoint="GET /tasks/{task_id}",
        request_in="query",
    ),
    Case(
        "task-awaiting-human",
        "GET",
        "/tasks/t-approval",
        200,
        endpoint="GET /tasks/{task_id}",
        request_in="query",
    ),
    Case("approvals", "GET", "/approvals", 200, endpoint="GET /approvals", request_in="query"),
    Case(
        "takeover-deliver",
        "POST",
        "/approvals/t-approval/takeover",
        200,
        endpoint="POST /approvals/{task_id}/takeover",
        payload={"decision": "deliver", "payload": {"artifact": "human.py"}},
    ),
    Case(
        "invitation-json",
        "GET",
        f"/invitations/{INVITATION_TOKEN}?format=json",
        200,
        endpoint="GET /invitations/{token}",
        token=None,
        request_in="query",
    ),
    Case(
        "accept-invitation-json",
        "POST",
        f"/invitations/{INVITATION_TOKEN}/accept?format=json",
        200,
        endpoint="POST /invitations/{token}/accept",
        payload={"actor": "web"},
        token=None,
    ),
)

ERROR_CASES: tuple[Case, ...] = (
    Case(
        "unauthorized",
        "GET",
        "/usage",
        401,
        token=None,
        error=True,
        expected_headers=(("www-authenticate", "Bearer"),),
        request_in="query",
    ),
    Case("unknown-task", "GET", "/tasks/missing", 404, error=True, request_in="query"),
    Case(
        "get-on-post-route",
        "GET",
        "/tasks",
        405,
        error=True,
        expected_headers=(("allow", "POST"),),
        request_in="query",
    ),
    Case(
        "post-on-get-route",
        "POST",
        "/members",
        405,
        payload={},
        error=True,
        expected_headers=(("allow", "GET"),),
    ),
    Case("unknown-route", "GET", "/no-such-route", 404, error=True, request_in="query"),
    Case(
        "invalid-submit",
        "POST",
        "/tasks",
        400,
        payload={"goal": "   ", "to": "pm"},
        error=True,
    ),
    Case("unknown-agent", "GET", "/usage?agent=ghost", 400, error=True, request_in="query"),
    Case(
        "takeover-unknown-task",
        "POST",
        "/approvals/missing/takeover",
        404,
        payload={"decision": "cancel"},
        error=True,
    ),
    Case(
        "takeover-invalid-state",
        "POST",
        "/approvals/t-running/takeover",
        400,
        payload={"decision": "cancel"},
        error=True,
    ),
    Case(
        "takeover-invalid-decision",
        "POST",
        "/approvals/t-approval/takeover",
        400,
        payload={"decision": "explode"},
        error=True,
    ),
    Case(
        "get-on-takeover-route",
        "GET",
        "/approvals/t-approval/takeover",
        405,
        error=True,
        expected_headers=(("allow", "POST"),),
        request_in="query",
    ),
    Case("members-invalid-limit", "GET", "/members?limit=0", 400, error=True, request_in="query"),
    Case(
        "invitation-not-found",
        "GET",
        "/invitations/inv_missing?format=json",
        404,
        token=None,
        error=True,
        request_in="query",
    ),
)


def _assert_common_headers(response: Any) -> None:
    assert response.content_type.lower().startswith("application/json"), response.content_type
    assert response.headers.get("cache-control") == "no-store"


@pytest.mark.parametrize("case", SUCCESS_CASES, ids=lambda case: case.name)
def test_success_response_matches_schema_snapshot(server: Any, case: Case) -> None:
    response = request_json(
        server.url + case.path, method=case.method, payload=case.payload, token=case.token
    )
    assert response.status == case.status, response.body
    _assert_common_headers(response)
    assert case.endpoint is not None
    endpoint = SNAPSHOT.endpoints[case.endpoint]
    assert response.status == endpoint["status"], f"{case.endpoint} 快照状态与用例不一致"
    SNAPSHOT.assert_valid(response.body, endpoint["response"], path=case.name)


@pytest.mark.parametrize("case", ERROR_CASES, ids=lambda case: case.name)
def test_error_envelope_matches_schema_snapshot(server: Any, case: Case) -> None:
    response = request_json(
        server.url + case.path, method=case.method, payload=case.payload, token=case.token
    )
    assert response.status == case.status, response.body
    _assert_common_headers(response)
    SNAPSHOT.assert_valid(response.body, {"ref": "error"}, path=case.name)
    assert response.body["status"] == case.status
    for name, expected in case.expected_headers:
        assert response.headers.get(name) == expected


def test_internal_error_envelope_hides_details(broken_server: Any) -> None:
    response = request_json(broken_server.url + "/members")
    assert response.status == 500
    _assert_common_headers(response)
    SNAPSHOT.assert_valid(response.body, {"ref": "error"}, path="internal-error")
    assert response.body["error"] == "internal_error"
    assert response.body["status"] == 500
    assert response.body["hint"]
    assert "boom secret" not in json.dumps(response.body, ensure_ascii=False)
    assert "Traceback" not in json.dumps(response.body, ensure_ascii=False)


def test_snapshot_covers_at_least_six_endpoints() -> None:
    endpoints = set(SNAPSHOT.endpoints)
    assert len(endpoints) >= 11
    assert {
        "GET /health",
        "POST /tasks",
        "GET /tasks/{task_id}",
        "GET /approvals",
        "POST /approvals/{task_id}/takeover",
        "GET /usage",
    } <= endpoints
    covered = {case.endpoint for case in SUCCESS_CASES if case.endpoint is not None}
    assert len(covered) >= 6
    assert covered == endpoints, "快照中的端点必须都有成功响应回放"


def test_enum_snapshot_matches_runtime_constants() -> None:
    assert set(SNAPSHOT.enums["task_state"]) == TASK_STATES
    assert set(SNAPSHOT.enums["member_role"]) == MEMBER_ROLES
    assert set(SNAPSHOT.enums["invitation_status"]) == _INVITATION_STATUSES
    assert set(SNAPSHOT.enums["approval_decision"]) == {action["decision"] for action in _APPROVAL_ACTIONS}
    assert set(SNAPSHOT.enums["error_code"]) == CONTRACT_ERROR_CODES
    for code, status in ((code, spec.http_status) for code, spec in ERROR_SPECS.items() if spec.http_status):
        assert http_status_for(code) == status


def test_every_case_request_matches_request_schema() -> None:
    for case in SUCCESS_CASES:
        assert case.endpoint is not None
        request = SNAPSHOT.endpoints[case.endpoint]["request"]
        assert request["in"] == case.request_in, f"{case.name} 的请求位置与快照不一致"
        SNAPSHOT.assert_valid(request_view(case), request["schema"], path=f"{case.name}.request")


def test_approval_actions_are_a_closed_enum_and_payload_contract() -> None:
    actions = SNAPSHOT.data["definitions"]["approval"]["properties"]["actions"]
    assert actions["length"] == 3

    # 快照必须能区分三种 decision 的 payload 要求，而不是只校验字符串。
    requires = {action["decision"]: action["requires_payload"] for action in _APPROVAL_ACTIONS}
    assert requires == {"continue": True, "deliver": True, "cancel": False}
    assert set(requires) == set(SNAPSHOT.enums["approval_decision"])


def test_snapshot_rejects_field_and_enum_drift() -> None:
    health = {"ok": True, "version": "1.2.0", "org": "contract-demo", "roles": ["pm", "dev"]}
    assert SNAPSHOT.validate(health, {"ref": "health"}) == []

    extra = {**health, "debug": True}
    extra_errors = SNAPSHOT.validate(extra, {"ref": "health"})
    assert any("出现未声明的字段" in error and "debug" in error for error in extra_errors)

    bad_version = {**health, "version": "1.2"}
    assert any("不匹配" in error for error in SNAPSHOT.validate(bad_version, {"ref": "health"}))

    task = {
        "id": "t1",
        "state": "paused",
        "issuer": "human",
        "assignee": "pm",
        "goal": "交付",
        "acceptance": "",
        "progress": [],
        "result": None,
        "failure_reason": None,
        "rejections": 0,
        "children": [],
    }
    enum_errors = SNAPSHOT.validate(task, {"ref": "task"})
    assert any("不在枚举 task_state" in error for error in enum_errors)

    missing = {key: value for key, value in task.items() if key != "goal"}
    assert any("缺少必填字段 'goal'" in error for error in SNAPSHOT.validate(missing, {"ref": "task"}))


def test_snapshot_file_is_canonical_json() -> None:
    raw = SNAPSHOT_PATH.read_text(encoding="utf-8")
    assert raw == json.dumps(SNAPSHOT.data, indent=2, ensure_ascii=False) + "\n"


class _ForbiddenModel:
    def next_turn(self, role: str, observation: Any) -> dict[str, Any]:
        raise AssertionError(f"回放不应调用模型：{role}")


def _wait_for_approval(url: str, *, timeout: float = 10.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = request_json(url + "/approvals")
        assert response.status == 200, response.body
        if response.body["total"]:
            return response.body["approvals"][0]
        time.sleep(0.05)
    raise AssertionError("等待审批任务超时")


def test_real_org_approval_flow_and_replay_share_the_same_contract(
    real_server: tuple[Any, Any], tmp_path: Path
) -> None:
    api, org = real_server
    submitted = request_json(
        api.url + "/tasks",
        method="POST",
        payload={"goal": "交付登录功能", "acceptance": "可以登录", "to": "pm"},
    )
    assert submitted.status == 202, submitted.body
    SNAPSHOT.assert_valid(submitted.body, {"ref": "task_with_id"}, path="live.submit")

    approval = _wait_for_approval(api.url)
    approval_id = approval["id"]
    SNAPSHOT.assert_valid(approval, {"ref": "approval_item"}, path="live.approval")

    page = request_json(api.url + "/approvals")
    assert page.status == 200
    SNAPSHOT.assert_valid(page.body, {"ref": "approvals_page"}, path="live.approvals")
    assert page.body["total"] == 1
    assert page.body["approvals"][0]["id"] == approval_id
    assert {action["decision"] for action in page.body["approvals"][0]["actions"]} == set(
        SNAPSHOT.enums["approval_decision"]
    )

    detail = request_json(api.url + f"/tasks/{approval_id}")
    assert detail.status == 200
    SNAPSHOT.assert_valid(detail.body, {"ref": "task_detail"}, path="live.task")
    assert detail.body["state"] == "awaiting_human"
    assert detail.body["approval"]["reason"] == approval["reason"]

    takeover = request_json(
        api.url + f"/approvals/{approval_id}/takeover",
        method="POST",
        payload={"decision": "deliver", "payload": {"artifact": "human.py"}},
    )
    assert takeover.status == 200, takeover.body
    SNAPSHOT.assert_valid(takeover.body, {"ref": "task_with_id"}, path="live.takeover")
    assert takeover.body["state"] == "succeeded"
    assert takeover.body["result"] == {"artifact": "human.py"}

    cleared = request_json(api.url + "/approvals")
    assert cleared.status == 200
    SNAPSHOT.assert_valid(cleared.body, {"ref": "approvals_page"}, path="live.approvals-cleared")
    assert cleared.body["total"] == 0

    recording = org.export_recording(tmp_path / "approval-flow.rec")
    replayed = replay(recording, model=_ForbiddenModel())
    try:
        replayed_snapshot = replayed.task(approval_id)
        SNAPSHOT.assert_valid(replayed_snapshot, {"ref": "task"}, path="replay.task")
        assert replayed_snapshot["state"] == "succeeded"
        assert replayed_snapshot["result"] == {"artifact": "human.py"}
        assert replayed_snapshot["rejections"] == 3
    finally:
        replayed.stop()
