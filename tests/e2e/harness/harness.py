"""e2e 测试与被测系统之间唯一的接缝。

测试代码只通过 OrgHarness 驱动系统，不直接 import platoon 的内部模块。
这样实现怎么重构都不影响测试，测试也能保持"黑盒验证外部行为"。

被测系统需要在 `platoon.api` 中提供下面 PlatoonAPI / OrgHandle 描述的公开接口。
在实现出现之前，launch 会以 PlatoonNotImplemented 失败，这正是第 5 步要看到的红灯。
"""

from __future__ import annotations

import importlib
import time
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Any, Protocol, TypeVar

from .timing import scaled

T = TypeVar("T")

# ---------------------------------------------------------------------------
# 对外可见的状态与代码（与 FEATURES.md 一致）
# ---------------------------------------------------------------------------
# 任务状态（第 3、7 节）。delivered = 已交付成功、待发起方验收。
TASK_STATES = {
    "accepted",
    "running",
    "delivered",
    "succeeded",
    "failed",
    "cancelled",
    "degraded",
    "awaiting_human",
}
TERMINAL_TASK_STATES = {"succeeded", "failed", "cancelled"}

# agent 生命周期状态（F-LIFE-001）
LIFE_STATES = {"unconfigured", "standby", "active", "suspended", "exited"}

# 监督者状态（F-SUP-005）
SUPERVISOR_STATES = {"normal", "degraded", "awaiting_human"}

# 动作被拒绝时的错误代码（出现在 action_result.error 或 PlatoonError.code）
ERR_NOT_DIRECT_SUBORDINATE = "not_direct_subordinate"
ERR_KB_NOT_FOUND = "kb_not_found"
ERR_KB_NOT_OWNER = "kb_not_owner"
# F-STATE-003：写入声明的基准版本已过期，条目已被他人更新。
ERR_KB_VERSION_CONFLICT = "kb_version_conflict"
# 动作参数类型非法（如 base_version 不是正整数）沿用 HTTP/CLI 的同一契约错误码。
ERR_INVALID_REQUEST = "invalid_request"
ERR_TOOL_NOT_ALLOWED = "tool_not_allowed"
ERR_TASK_ALREADY_ENDED = "task_already_ended"
ERR_INVALID_ORG_SPEC = "invalid_org_spec"
ERR_MODEL_UNAVAILABLE = "model_unavailable"
ERR_OUTSIDE_WORKSPACE = "outside_workspace"
# 阶段二新增：录制损坏与回放分叉。它们是 API/CLI 的稳定错误码，不参与 agent 动作结果。
ERR_INVALID_RECORDING = "invalid_recording"
ERR_REPLAY_DIVERGED = "replay_diverged"
# GA 加固：外部请求超过组织声明的限流阈值。
ERR_RATE_LIMITED = "rate_limited"
# F-COLLAB-001：协作请求对象未定义 / 当前没有可答复的待处理请求。
ERR_UNKNOWN_AGENT = "unknown_agent"
ERR_INVALID_STATE = "invalid_state"
# F-COLLAB-002：按能力找人时组织里没有可用且具备该能力的其他 agent。
ERR_NO_CAPABLE_AGENT = "no_capable_agent"

# 任务失败或取消的原因代码（task["failure_reason"]）
REASON_BUDGET_EXHAUSTED = "budget_exhausted"
REASON_ASSIGNEE_LOST = "assignee_lost"
REASON_AGENT_SUSPENDED = "agent_suspended"
REASON_ORG_STOPPED = "org_stopped"
REASON_INVALID_OUTPUT = "invalid_output"
REASON_MODEL_UNAVAILABLE = "model_unavailable"
# GA 加固：agent 在某一轮里抛出未捕获异常，当前任务失败，随后触发重启钩子。
REASON_AGENT_CRASHED = "agent_crashed"

# 内置工具（F-AGENT-006），通过 call_tool 动作使用：
#   read_file   args={"path"}             → result {"content"}
#   write_file  args={"path", "content"}  → result {}
#   run_tests   args={}                   → result {"passed": bool, "output": str}
# 路径相对于该 agent 的工作副本；越出工作区 → error outside_workspace，并记一次违规。
TOOLS = {"read_file", "write_file", "run_tests"}


class PlatoonNotImplemented(AssertionError):
    """被测系统尚未提供公开接口。属于"功能未实现"的合理红灯。"""


# ---------------------------------------------------------------------------
# 被测系统必须提供的公开接口（契约）
# ---------------------------------------------------------------------------
class OrgHandle(Protocol):
    """一个运行中（或已停止）的组织。stop() 之后所有查询仍然可用。

    人类操作被拒绝时抛出异常，异常带 .code（见上方 ERR_*）。
    """

    # 组织与生命周期
    def agents(self) -> dict[str, dict[str, Any]]: ...
    #   name -> {"role", "reports_to", "state", "model", "duty"}
    def tree(self) -> dict[str, Any]: ...
    #   {"name": "human", "children": [{"name": "pm", "state": ..., "children": [...]}]}
    def stop(self) -> None: ...

    # 任务
    def submit(
        self,
        goal: str,
        acceptance: str,
        to: str,
        *,
        actor: str | None = None,
        priority: int = 0,
        deadline: str | None = None,
    ) -> str: ...
    #   人类下发任务，返回 task_id；priority 为整数（越大越先执行），deadline 为可选
    #   ISO 8601 时间字符串；同优先级时更早截止优先，无截止时间排最后，再按 FIFO。
    def task(self, task_id: str) -> dict[str, Any]: ...
    #   {"id", "state", "issuer", "assignee", "goal", "acceptance",
    #    "priority": int, "deadline": str | None,
    #    "progress": [str, ...]（按时间顺序）, "result": {...} | None,
    #    "failure_reason": str | None, "rejections": int, "children": [task_id, ...],
    #    "collaborations": [{"id", "task", "from", "to", "ask", "status",
    #                        "response", "reason", "timeout_s"}, ...]}
    #   有工作区时，执行方交付成功的 result 还带 "change"：一份可以用 git apply
    #   合并进工作区的统一 diff（F-AGENT-005）。
    #   collaborations 按请求创建顺序记录该任务的平级协作请求与最新结果（F-COLLAB-001）。
    def cancel(self, task_id: str) -> None: ...

    # 监督与人工接管
    def supervisor(self) -> dict[str, Any]: ...
    #   {"state", "reason": str | None, "task": task_id | None,
    #    "events": [{"kind": ..., "agent": ..., "task": ...}, ...]}
    def takeover(self, task_id: str, decision: str, payload: Any = None) -> None: ...
    #   decision ∈ {"continue", "deliver", "cancel"}
    #   continue: payload = 给执行方的指示（str）；deliver: payload = 结果（dict）
    def violations(self, agent: str) -> int: ...

    # 频道、知识、预算
    def publish(self, channel: str, body: Any) -> None: ...  # 人类向频道发布
    def received(self, agent: str) -> list[dict[str, Any]]: ...  # [{"channel", "body"}]
    def kb_get(self, key: str) -> dict[str, Any]: ...  # {"value", "version", "owner"}
    def budget(self, agent: str | None = None) -> dict[str, int]: ...  # {"used", "limit"}
    def usage(self, agent: str | None = None) -> dict[str, Any]: ...

    #   {"used", "limit", "remaining", "model_calls", "model_cost", "spend", "utilization"}

    # 经验库（F-EVO-001）
    def experiences(self, agent: str | None = None) -> list[dict[str, Any]]: ...
    #   [{"id", "agent", "task", "kind", "goal", "acceptance", "reason", "summary"}]
    #   kind ∈ {"success", "rejection", "failure"}；按沉淀顺序返回，每条经验都带来源
    #   任务 ID（task）；不传 agent 返回全部，未知 agent 抛 unknown_agent。

    # 进化提案（F-EVO-002）
    def evolutions(self, agent: str | None = None) -> list[dict[str, Any]]: ...
    #   [{"id", "agent", "version", "field", "content", "rationale", "evidence", "status"}]
    #   id 为全组织按创建顺序递增的 p1、p2…；version 为按 agent 独立递增的正整数；
    #   field ∈ {"duty", "habit"}；evidence 是该 agent 自己的非空经验 ID 列表；
    #   status 固定为 "proposed"；不传 agent 返回全部，未知角色抛 unknown_agent。

    # 录制
    def export_recording(self, path: Path) -> Path: ...


class LLMProvider(Protocol):
    """模型服务（F-AGENT-001）。测试里由 FakeLLM 提供，见 fake_llm.py。"""

    def check(self, model: str) -> None: ...  # 不可用时抛出异常
    def complete(self, model: str, messages: list[dict[str, str]]) -> dict[str, Any]: ...

    #   返回 {"text": str, "cost": int}


class PlatoonAPI(Protocol):
    def launch(
        self, spec_path: Path, *, model: Any, llm: LLMProvider | None = None, record_dir: Path
    ) -> OrgHandle: ...
    #   声明里 model 为 "scripted" 的角色用 model（ScriptedModel），其余角色用 llm。
    #   声明非法时抛出异常：.code == "invalid_org_spec"，并带 .location 与 .reason。
    #   某个角色的模型不可用时抛出异常：.code == "model_unavailable"，.reason 里有模型名。
    def replay(self, recording: Path, *, model: Any) -> OrgHandle: ...
    #   重放一份录制。model 仅用于证明回放期间没有调用模型。
    def compare(self, recording: Path, *, spec: Path | None = None, model: Any = None) -> dict[str, Any]: ...
    #   阶段三（F-REC-003）：用同一份录制的输入，在候选声明/模型下重新运行并返回差异。
    #   {"org", "baseline", "candidate", "differences", "changed", "human_actions"}
    def load_recording(self, recording: Path) -> dict[str, list[dict[str, Any]]]: ...

    #   {"messages": [...], "task_events": [{"task", "state"}, ...],
    #    "model_calls": [{"role", "observation", "turn"}, ...]}
    #   阶段三导出的录制还会带 tasks / budget，供 compare() 作基线。


def load_api() -> PlatoonAPI:
    try:
        return importlib.import_module("platoon.api")
    except ModuleNotFoundError as exc:
        raise PlatoonNotImplemented(
            "platoon.api 尚未实现：需要提供 launch()、replay()、load_recording()，"
            "见 tests/e2e/harness/harness.py"
        ) from exc


# ---------------------------------------------------------------------------
# 测试侧的便利封装
# ---------------------------------------------------------------------------
# 默认等待上限。CI 机器可能被多个任务挤占，5 秒对一次「启动组织 → 调度器执行」
# 并不宽裕；按协调手册 P-04，统一放宽到 10 秒。实际值会再乘以
# PLATOON_TEST_TIME_SCALE，慢机器可在不改用例的情况下整体放大。
DEFAULT_TIMEOUT = 10.0

# 轮询间隔从 1ms 起步，按 2 倍退避到 20ms。多数操作在第一次或第二次探测就完成，
# 1ms 起步能显著加快收敛；长等待又不会退化成忙等。
POLL_INTERVAL_START = 0.001
POLL_INTERVAL_MAX = 0.02


def next_poll_interval(current: float, *, cap: float = POLL_INTERVAL_MAX) -> float:
    """下一次轮询的间隔：倍增至 cap 后保持不变。"""
    if current <= 0:
        raise ValueError(f"轮询间隔必须为正数：{current!r}")
    return min(cap, current * 2)


def wait_until(
    probe: Callable[[], T],
    predicate: Callable[[T], bool],
    *,
    timeout: float = DEFAULT_TIMEOUT,
    interval: float = POLL_INTERVAL_START,
    what: str = "条件",
) -> T:
    """轮询直到 predicate 成立；超时则以最后一次观察值报错，便于定位。"""
    timeout = scaled(timeout)
    deadline = time.monotonic() + timeout
    polls = 0
    last = probe()
    polls += 1
    while not predicate(last):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AssertionError(f"等待{what}超时（{timeout}s，轮询 {polls} 次），最后观察到：{last!r}")
        # 最后一段不要睡过 deadline，否则反馈会变慢。
        time.sleep(min(interval, remaining))
        interval = next_poll_interval(interval)
        last = probe()
        polls += 1
    return last


def _wait_for(
    probe: Callable[[], T | None],
    predicate: Callable[[T | None], bool],
    *,
    timeout: float,
    what: str,
) -> T:
    """``wait_until`` 的非空版本：等待到条件成立，并断言观察值确实存在。"""
    found = wait_until(probe, predicate, timeout=timeout, what=what)
    assert found is not None
    return found


def _require_known(states: Collection[str], known: Collection[str], kind: str) -> None:
    """提前拒绝测试里写错的状态字面量，避免等满超时才报出难懂的失败。"""
    unknown = set(states) - set(known)
    assert not unknown, f"测试里用了未定义的{kind}：{unknown}"


def expect_error(fn: Callable[[], Any], code: str) -> BaseException:
    """调用 fn，断言它抛出带指定 .code 的异常，并返回该异常。

    NotImplementedError 原样抛出，不当作"预期的异常"：否则骨架阶段的"未实现"
    会被误判为"抛错了但代码不对"，从待办变成真实失败。
    """
    try:
        fn()
    except NotImplementedError:
        raise
    except Exception as exc:
        caught: BaseException = exc
    else:
        raise AssertionError(f"期望抛出错误 {code}，但没有抛出")
    actual = getattr(caught, "code", None)
    assert actual == code, f"期望错误代码 {code}，实际为 {actual!r}：{caught!r}"
    return caught


def stays(probe: Callable[[], T], predicate: Callable[[T], bool], *, duration: float = 0.3) -> T:
    """在一段时间内持续满足条件（用于断言"不会发生"）。"""
    duration = scaled(duration)
    deadline = time.monotonic() + duration
    last = probe()
    while time.monotonic() < deadline:
        assert predicate(last), f"条件在 {duration}s 内被打破，观察到：{last!r}"
        time.sleep(0.02)
        last = probe()
    assert predicate(last), f"条件在 {duration}s 内被打破，观察到：{last!r}"
    return last


def stop_org(org: OrgHandle) -> None:
    """停止测试组织，并确保底层调度线程真的退出。

    ``Org.stop()`` 在组织已经被录制中的 ``stop`` 动作标记为停止时会提前返回。
    对回放句柄来说，这意味着调度线程可能仍在运行，后续用例会看到残留线程。
    这里在公开 ``stop()`` 之后补一次幂等的调度器关闭；只用于测试清理，不改变
    被测系统的公开行为。
    """
    try:
        org.stop()
    finally:
        scheduler = getattr(org, "scheduler", None)
        stop = getattr(scheduler, "stop", None)
        is_running = getattr(scheduler, "is_running", None)
        if callable(stop) and (not callable(is_running) or is_running()):
            stop()


class OrgHarness:
    """包一层 OrgHandle，提供测试常用的等待与查询。"""

    def __init__(self, org: OrgHandle):
        self.org = org

    # ---- 任务 ----------------------------------------------------------
    def _task_or_none(self, task_id: str) -> dict[str, Any] | None:
        """任务可能在下一次轮询前才可见；把"暂时查不到"当作尚未就绪。"""
        try:
            return self.org.task(task_id)
        except KeyError:
            return None

    def wait_task(self, task_id: str, *states: str, timeout: float = DEFAULT_TIMEOUT) -> dict[str, Any]:
        _require_known(states, TASK_STATES, "任务状态")
        return _wait_for(
            lambda: self._task_or_none(task_id),
            lambda t: t is not None and t["state"] in states,
            timeout=timeout,
            what=f"任务 {task_id} 进入 {states}",
        )

    def child(self, parent_id: str, assignee: str) -> dict[str, Any] | None:
        for cid in self.org.task(parent_id)["children"]:
            c = self._task_or_none(cid)
            if c is not None and c["assignee"] == assignee:
                return c
        return None

    def wait_child(
        self, parent_id: str, assignee: str, *states: str, timeout: float = DEFAULT_TIMEOUT
    ) -> dict[str, Any]:
        """等待 parent 派生出执行方为 assignee 的子任务（并可要求其进入某些状态）。"""
        _require_known(states, TASK_STATES, "任务状态")
        return _wait_for(
            lambda: self.child(parent_id, assignee),
            lambda c: c is not None and (not states or c["state"] in states),
            timeout=timeout,
            what=f"{parent_id} 派给 {assignee} 的子任务进入 {states or '任意状态'}",
        )

    # ---- agent / 监督 ----------------------------------------------------
    def wait_agent(self, name: str, state: str, timeout: float = DEFAULT_TIMEOUT) -> dict[str, Any]:
        _require_known({state}, LIFE_STATES, "生命周期状态")
        return _wait_for(
            lambda: self.org.agents().get(name),
            lambda a: a is not None and a["state"] == state,
            timeout=timeout,
            what=f"agent {name} 进入 {state}",
        )

    def wait_supervisor(self, state: str, timeout: float = DEFAULT_TIMEOUT) -> dict[str, Any]:
        _require_known({state}, SUPERVISOR_STATES, "监督状态")
        return _wait_for(
            self.org.supervisor,
            lambda s: s is not None and s["state"] == state,
            timeout=timeout,
            what=f"监督者进入 {state}",
        )

    def __getattr__(self, name: str) -> Any:
        return getattr(self.org, name)
