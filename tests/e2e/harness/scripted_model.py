"""脚本化模型：e2e 测试里替代真实 LLM。

每个角色按顺序消费一串预先写好的"回合"，让 agent 行为完全确定。
被测系统需要支持 `model: scripted`，并从 harness 提供的脚本里取回合。

回合的动作词表（action）是 agent 能对外做的事，与 FEATURES.md 对应：
  delegate   向直接下级委派任务          F-TASK-001/002
  report     汇报进度                    F-TASK-003
  deliver    交付结果（success/failure）  F-TASK-004
  reject     打回下级的结果              F-TASK-005
  accept     验收通过下级的结果
  call_tool  调用工具                    F-SUP-004
  read_kb    读取共享知识                F-STATE-001
  write_kb   写入共享知识                F-STATE-002
  publish    向频道发布消息              F-COMM-001
  collab_request  向组织内任一其他 agent 发起不转移责任的协作请求  F-COLLAB-001
                  也可以按能力找人：collab_request {capability, ask}  F-COLLAB-002
  collab_respond  接受或拒绝收到的协作请求                    F-COLLAB-001
  propose_evolution  基于自己的经验提出带版本号的自我改进提案     F-EVO-002
  hang       停止发出存活信号（模拟失联）  F-SUP-001
  spend      消耗指定数量的预算           F-BUDGET-001
  wait       结束本轮，等待下一个事件（不是动作，不产生 action_result）

动作参数：
  delegate   to, goal, acceptance, priority?, deadline?（可选任务调度字段）
  report     progress
  deliver    status="success" 且 artifact=...，或 status="failure" 且 reason=...
  reject     reason          —— 作用于当前观察中的那份交付
  accept                     —— 同上
  call_tool  tool, args={...}   —— 内置工具见 harness.TOOLS
  read_kb    key
  write_kb   key, value, base_version?   —— 可选基准版本，过期时返回 kb_version_conflict
  publish    channel, body
  collab_request  to, ask 或 capability, ask
                 —— to 与 capability 二选一：to 是任一其他角色；capability 按能力标签
                    由系统选出可用候选（F-COLLAB-002）；ask 是非空请求描述
  collab_respond  decision, response?   —— decision ∈ {accept, reject}，作用于触发本轮的那条请求
  propose_evolution  field, content, evidence, rationale?   —— field ∈ {duty, habit}，evidence 是自己经验 ID 列表
  hang                       —— 此后不再发出存活信号，也不再取回合
  spend      amount          —— 只有 spend 消耗预算

运行约定（被测系统需遵守）：
  - agent 每收到一个事件，就开始一轮：连续取回合并执行，直到本轮结束，然后等待下一个事件。
    本轮结束的条件：取到 None；或刚执行完 deliver / hang；或取到 wait。
    一轮中第一次取回合时，观察是触发这一轮的事件；之后每次取回合时，观察是上一个动作的 action_result。
  - 观察是 dict，必有 "event" 字段：
      task_assigned   {"task": 任务}            —— 收到委派
      task_delivered  {"task": 子任务}          —— 下级交付成功，等待我验收
      task_rejected   {"task": 任务, "reason"}  —— 我的交付被打回
      task_failed     {"task": 子任务}          —— 下级的任务失败（含失败原因）
      task_cancelled  {"task": 任务}
      instruction     {"task": 任务, "text"}    —— 人工接管后给出的指示
      collab_requested {"task": 发起方任务, "request": 协作请求}  —— 收到平级协作请求
      collab_answered  {"task": 发起方任务, "request": 协作请求}  —— 我的协作请求已获答复（含超时拒绝）
      action_result   {"action", "ok", "result", "error"}  —— 上一个动作的结果
  - 被拒绝的动作也会产生 action_result（ok=False，error 为错误代码）。
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

ACTIONS = {
    "delegate",
    "report",
    "deliver",
    "reject",
    "accept",
    "call_tool",
    "read_kb",
    "write_kb",
    "publish",
    "collab_request",
    "collab_respond",
    "propose_evolution",
    "hang",
    "spend",
    "wait",
}


def turn(action: str, **params: Any) -> dict[str, Any]:
    if action not in ACTIONS:
        raise ValueError(f"未知动作 {action!r}，可选：{sorted(ACTIONS)}")
    return {"action": action, **params}


WAIT = {"action": "wait"}


def panic(reason: str = "scripted panic") -> dict[str, Any]:
    """注入一次运行期崩溃（F-SUP-007）。

    这不是 agent 动作；``ScriptedModel`` 取到它时直接抛 ``RuntimeError(reason)``，模拟
    "模型适配器/动作执行运行期崩溃"。被测系统应捕获它，让当前任务以 ``agent_crashed``
    失败，再通过重启钩子恢复该 agent，调度线程继续运行。
    """
    return {"action": "__panic__", "reason": reason}


@dataclass
class ScriptedModel:
    """按角色排队的回合脚本，并记录每次被调用的输入，供断言和回放核对。"""

    _scripts: dict[str, deque] = field(default_factory=lambda: defaultdict(deque))
    calls: list[dict[str, Any]] = field(default_factory=list)

    def script(self, role: str, *turns: dict[str, Any]) -> ScriptedModel:
        self._scripts[role].extend(turns)
        return self

    # 被测系统调用此方法取下一个回合
    def next_turn(self, role: str, observation: Any) -> dict[str, Any] | None:
        self.calls.append({"role": role, "observation": observation})
        queue = self._scripts.get(role)
        if not queue:
            return None
        turn = queue.popleft()
        if isinstance(turn, dict) and turn.get("action") == "__panic__":
            raise RuntimeError(str(turn.get("reason") or "scripted panic"))
        return turn

    def remaining(self, role: str) -> int:
        return len(self._scripts.get(role, ()))

    def calls_for(self, role: str) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["role"] == role]

    def observations(self, role: str, event: str | None = None) -> list[dict[str, Any]]:
        """该角色收到过的观察（可按 event 过滤），按时间顺序。"""
        obs = [c["observation"] for c in self.calls_for(role)]
        return [o for o in obs if isinstance(o, dict) and (event is None or o.get("event") == event)]

    def action_results(self, role: str, action: str) -> list[dict[str, Any]]:
        return [o for o in self.observations(role, "action_result") if o.get("action") == action]


class ForbiddenModel:
    """拒绝任何模型调用的替身，用于回放/对比必须不触碰模型的用例。"""

    def next_turn(self, role: str, observation: Any) -> dict[str, Any]:
        raise AssertionError(f"回放不应调用模型：{role}")
