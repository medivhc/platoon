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
  hang       停止发出存活信号（模拟失联）  F-SUP-001
  spend      消耗指定数量的预算           F-BUDGET-001
"""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any


ACTIONS = {
    "delegate", "report", "deliver", "reject", "accept", "call_tool",
    "read_kb", "write_kb", "publish", "hang", "spend",
}


def turn(action: str, **params: Any) -> dict[str, Any]:
    if action not in ACTIONS:
        raise ValueError(f"未知动作 {action!r}，可选：{sorted(ACTIONS)}")
    return {"action": action, **params}


@dataclass
class ScriptedModel:
    """按角色排队的回合脚本，并记录每次被调用的输入，供断言和回放核对。"""

    _scripts: dict[str, deque] = field(default_factory=lambda: defaultdict(deque))
    calls: list[dict[str, Any]] = field(default_factory=list)

    def script(self, role: str, *turns: dict[str, Any]) -> "ScriptedModel":
        self._scripts[role].extend(turns)
        return self

    # 被测系统调用此方法取下一个回合
    def next_turn(self, role: str, observation: Any) -> dict[str, Any] | None:
        self.calls.append({"role": role, "observation": observation})
        queue = self._scripts.get(role)
        return queue.popleft() if queue else None

    def remaining(self, role: str) -> int:
        return len(self._scripts.get(role, ()))

    def calls_for(self, role: str) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["role"] == role]
