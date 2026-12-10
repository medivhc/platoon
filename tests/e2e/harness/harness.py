"""e2e 测试与被测系统之间唯一的接缝。

测试代码只通过 OrgHarness 驱动系统，不直接 import platoon 的内部模块。
这样实现怎么重构都不影响测试，测试也能保持"黑盒验证外部行为"。

被测系统需要在 `platoon.api` 中提供下面 PlatoonAPI / OrgHandle 描述的公开接口。
在实现出现之前，launch 会以 PlatoonNotImplemented 失败，这正是第 5 步要看到的红灯。
"""
from __future__ import annotations

import importlib
import time
from pathlib import Path
from typing import Any, Callable, Protocol, TypeVar

T = TypeVar("T")

# 任务的对外可见状态（与 FEATURES.md 第 3、7 节一致）
TASK_STATES = {
    "accepted", "running", "succeeded", "failed", "cancelled",
    "rejected", "degraded", "awaiting_human",
}
TERMINAL_TASK_STATES = {"succeeded", "failed", "cancelled"}

# agent 生命周期状态（F-LIFE-001）
LIFE_STATES = {"unconfigured", "standby", "active", "exited"}

# 监督者状态（F-SUP-005）
SUPERVISOR_STATES = {"normal", "degraded", "awaiting_human"}


class PlatoonNotImplemented(AssertionError):
    """被测系统尚未提供公开接口。属于"功能未实现"的合理红灯。"""


# ---------------------------------------------------------------------------
# 被测系统必须提供的公开接口（契约）
# ---------------------------------------------------------------------------
class OrgHandle(Protocol):
    # 组织与生命周期
    def agents(self) -> dict[str, dict[str, Any]]: ...          # name -> {role, reports_to, state}
    def tree(self) -> dict[str, Any]: ...                        # 汇报树
    def stop(self) -> None: ...

    # 任务
    def submit(self, goal: str, acceptance: str, to: str) -> str: ...   # 人类下发，返回 task_id
    def task(self, task_id: str) -> dict[str, Any]: ...
    #   返回字段至少包含：state, issuer, assignee, progress(list), result,
    #   failure_reason, rejections(int), children(list[task_id])
    def cancel(self, task_id: str) -> None: ...

    # 监督与人工接管
    def supervisor(self) -> dict[str, Any]: ...                 # {state, reason}
    def takeover(self, task_id: str, decision: str, payload: Any = None) -> None: ...
    #   decision ∈ {"continue", "deliver", "cancel"}
    def violations(self, agent: str) -> int: ...

    # 频道、知识、预算
    def received(self, agent: str) -> list[dict[str, Any]]: ...  # 该 agent 收到的频道消息
    def kb_get(self, key: str) -> dict[str, Any]: ...            # {value, version, owner}
    def budget(self, agent: str | None = None) -> dict[str, int]: ...  # {used, limit}

    # 录制
    def export_recording(self, path: Path) -> Path: ...


class PlatoonAPI(Protocol):
    def launch(self, spec_path: Path, *, model: Any, record_dir: Path) -> OrgHandle: ...
    #   声明非法时抛出 InvalidOrgSpec，异常带 .location 与 .reason
    def replay(self, recording: Path) -> OrgHandle: ...


def load_api() -> PlatoonAPI:
    try:
        return importlib.import_module("platoon.api")  # type: ignore[return-value]
    except ModuleNotFoundError as exc:
        raise PlatoonNotImplemented(
            "platoon.api 尚未实现：需要提供 launch() 与 replay()，见 tests/e2e/harness/harness.py"
        ) from exc


# ---------------------------------------------------------------------------
# 测试侧的便利封装
# ---------------------------------------------------------------------------
def wait_until(
    probe: Callable[[], T],
    predicate: Callable[[T], bool],
    *,
    timeout: float = 5.0,
    interval: float = 0.02,
    what: str = "条件",
) -> T:
    """轮询直到 predicate 成立；超时则以最后一次观察值报错，便于定位。"""
    deadline = time.monotonic() + timeout
    last = probe()
    while not predicate(last):
        if time.monotonic() > deadline:
            raise AssertionError(f"等待{what}超时（{timeout}s），最后观察到：{last!r}")
        time.sleep(interval)
        last = probe()
    return last


class OrgHarness:
    """包一层 OrgHandle，提供测试常用的等待与查询。"""

    def __init__(self, org: OrgHandle):
        self.org = org

    def wait_task(self, task_id: str, *states: str, timeout: float = 5.0) -> dict[str, Any]:
        unknown = set(states) - TASK_STATES
        assert not unknown, f"测试里用了未定义的任务状态：{unknown}"
        return wait_until(
            lambda: self.org.task(task_id),
            lambda t: t["state"] in states,
            timeout=timeout,
            what=f"任务 {task_id} 进入 {states}",
        )

    def wait_agent(self, name: str, state: str, timeout: float = 5.0) -> dict[str, Any]:
        assert state in LIFE_STATES, f"未定义的生命周期状态：{state}"
        return wait_until(
            lambda: self.org.agents()[name],
            lambda a: a["state"] == state,
            timeout=timeout,
            what=f"agent {name} 进入 {state}",
        )

    def wait_supervisor(self, state: str, timeout: float = 5.0) -> dict[str, Any]:
        assert state in SUPERVISOR_STATES, f"未定义的监督状态：{state}"
        return wait_until(
            self.org.supervisor,
            lambda s: s["state"] == state,
            timeout=timeout,
            what=f"监督者进入 {state}",
        )

    def __getattr__(self, name: str) -> Any:
        return getattr(self.org, name)
