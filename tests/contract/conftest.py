"""契约测试夹具：确定性假组织与真实组织的内嵌 HTTP 服务。"""

from __future__ import annotations

from collections.abc import Iterator
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from platoon.errors import PlatoonError
from platoon.httpapi import create_server
from tests.contract.schema_support import TOKEN

INVITATION_TOKEN = "inv_contract_ok"

_ACTIONS = [
    {"decision": "continue", "requires_payload": True, "description": "给出指示后继续"},
    {"decision": "deliver", "requires_payload": True, "description": "直接交付人工结果"},
    {"decision": "cancel", "requires_payload": False, "description": "取消该任务"},
]


class _FakeRoles(dict):
    pass


class _FakeSpec:
    name = "contract-demo"
    roles = _FakeRoles({"pm": None, "dev": None})


class FakeOrg:
    """只实现 HTTP 层用到的Org 方法，响应形状与真实实现保持一致。"""

    def __init__(self) -> None:
        self.spec = _FakeSpec()
        self._tasks: dict[str, dict[str, Any]] = {
            "t-running": self._task("t-running", "running", "human", "pm"),
            "t-approval": self._task(
                "t-approval",
                "awaiting_human",
                "pm",
                "dev",
                goal="实现登录接口",
                acceptance="单测通过",
                result={"artifact": "v3.py"},
                rejections=3,
            ),
            "t-created": self._task("t-created", "running", "human", "pm"),
        }
        self._approval_pending = True
        self._accepted = False

    @staticmethod
    def _task(task_id: str, state: str, issuer: str, assignee: str, **extra: Any) -> dict[str, Any]:
        return {
            "id": task_id,
            "state": state,
            "issuer": issuer,
            "assignee": assignee,
            "goal": extra.get("goal", "交付登录功能"),
            "acceptance": extra.get("acceptance", "可以登录"),
            "priority": extra.get("priority", 0),
            "deadline": extra.get("deadline"),
            "progress": extra.get("progress", []),
            "result": extra.get("result"),
            "failure_reason": extra.get("failure_reason"),
            "rejections": extra.get("rejections", 0),
            "children": extra.get("children", []),
            "collaborations": extra.get("collaborations", []),
        }

    def approvals(self) -> list[dict[str, Any]]:
        if not self._approval_pending:
            return []
        item = deepcopy(self._tasks["t-approval"])
        item["reason"] = "连续打回 3 次（上限 2），最近一次：第三次仍不行"
        item["actions"] = deepcopy(_ACTIONS)
        return [item]

    def task(self, task_id: str) -> dict[str, Any]:
        try:
            return deepcopy(self._tasks[task_id])
        except KeyError:
            raise PlatoonError("unknown_task", reason=f"未定义任务 {task_id}") from None

    def submit(
        self,
        goal: str,
        acceptance: str,
        to: str,
        *,
        priority: int = 0,
        deadline: str | None = None,
    ) -> str:
        if to not in self.spec.roles:
            raise PlatoonError("unknown_agent", reason=f"未定义角色 {to}")
        self._tasks["t-created"] = self._task(
            "t-created",
            "running",
            "human",
            to,
            goal=goal,
            acceptance=acceptance,
            priority=priority,
            deadline=deadline,
        )
        return "t-created"

    def takeover(
        self,
        task_id: str,
        decision: str,
        payload: Any = None,
        *,
        actor: str | None = None,
    ) -> None:
        del actor  # 契约快照不区分成员身份；真实成员校验由 HTTP 用例覆盖。
        snapshot = self.task(task_id)
        if snapshot["state"] != "awaiting_human":
            raise PlatoonError("invalid_state", reason=f"任务 {task_id} 不在等待人工接管状态")
        if decision == "cancel":
            snapshot["state"] = "cancelled"
        elif decision == "deliver":
            snapshot["state"] = "succeeded"
            snapshot["result"] = payload
        else:
            snapshot["state"] = "running"
        self._tasks[task_id] = snapshot
        self._approval_pending = False

    def usage(self, agent: str | None = None) -> dict[str, Any]:
        total = {
            "used": 120,
            "limit": 20000,
            "remaining": 19880,
            "model_calls": 3,
            "model_cost": 12,
            "spend": 0,
            "utilization": 0.006,
        }
        if agent is None:
            return total
        if agent not in self.spec.roles:
            raise PlatoonError("unknown_agent", reason=f"未定义角色 {agent}")
        return {**total, "used": 60, "remaining": 9940, "limit": 10000}

    def members_page(
        self,
        *,
        actor: str | None = None,
        role: str | None = None,
        query: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> dict[str, Any]:
        items = [
            {
                "name": "human",
                "role": "owner",
                "display_name": "Human",
                "joined_at": "2026-12-13T12:00:00+00:00",
                "invited_by": None,
            }
        ]
        if self._accepted:
            items.append(
                {
                    "name": "web",
                    "role": "member",
                    "display_name": None,
                    "joined_at": "2026-12-13T12:10:00+00:00",
                    "invited_by": "human",
                }
            )
        if role is not None:
            items = [item for item in items if item["role"] == role]
        page = items[offset:] if limit is None else items[offset : offset + limit]
        next_offset = offset + len(page) if limit is not None and offset + len(page) < len(items) else None
        return {
            "items": page,
            "total": len(items),
            "limit": limit,
            "offset": offset,
            "next_offset": next_offset,
        }

    def invitation(self, token: str) -> dict[str, Any]:
        if token != INVITATION_TOKEN:
            raise PlatoonError("invitation_not_found", reason=f"未定义邀请 {token}")
        return {
            "token": token,
            "name": "web",
            "role": "member",
            "invited_by": "human",
            "created_at": "2026-12-13T12:00:00+00:00",
            "expires_at": None,
            "status": "pending",
            "accepted_at": None,
            "revoked_by": None,
            "accept_path": f"/invitations/{token}",
        }

    def accept_invitation(self, token: str, *, actor: str | None = None) -> dict[str, Any]:
        self.invitation(token)
        self._accepted = True
        return {
            "name": "web",
            "role": "member",
            "display_name": actor,
            "joined_at": "2026-12-13T12:10:00+00:00",
            "invited_by": "human",
        }


class BrokenOrg(FakeOrg):
    def members_page(self, **_kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("boom secret")


@pytest.fixture
def org() -> FakeOrg:
    return FakeOrg()


@pytest.fixture
def server(org: FakeOrg) -> Iterator[Any]:
    api = create_server(org, token=TOKEN)  # type: ignore[arg-type]
    with api:
        yield api


@pytest.fixture
def broken_server() -> Iterator[Any]:
    api = create_server(BrokenOrg(), token=TOKEN)  # type: ignore[arg-type]
    with api:
        yield api


@pytest.fixture
def real_server(tmp_path: Path) -> Iterator[Any]:
    from platoon.api import launch
    from tests.e2e.harness import WAIT, ScriptedModel, turn

    spec = tmp_path / "org.yaml"
    spec.write_text(
        """\
org: contract-live
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
  dev:
    reports_to: pm
    budget: 10000
    model: scripted
rate_limit:
  max_requests: 1000
  window_s: 60
supervision:
  heartbeat_timeout_s: 1.0
  max_rejections: 2
  max_violations: 2
  max_invalid_outputs: 2
""",
        encoding="utf-8",
    )
    model = ScriptedModel()
    model.script(
        "pm",
        turn("delegate", to="dev", goal="实现登录接口", acceptance="单测通过"),
        WAIT,
        turn("reject", reason="缺少错误处理"),
        WAIT,
        turn("reject", reason="还是不行"),
        WAIT,
        turn("reject", reason="第三次仍不行"),
        WAIT,
    )
    model.script(
        "dev",
        turn("deliver", status="success", artifact="v1.py"),
        turn("deliver", status="success", artifact="v2.py"),
        turn("deliver", status="success", artifact="v3.py"),
    )
    launched = launch(spec, model=model, llm=None, record_dir=tmp_path / "recordings")
    api = create_server(launched, token=TOKEN)
    with api:
        yield api, launched
    launched.stop()
