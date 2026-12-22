"""LLM 决策循环：上下文、调用、解析、重试；返回回合与 cost。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Protocol

from .errors import ACTION_NAMES
from .experience import KIND_LABELS


class LLMProvider(Protocol):
    """与 harness 的 LLMProvider 保持结构一致。"""

    def check(self, model: str) -> None: ...

    def complete(self, model: str, messages: list[dict[str, str]]) -> dict[str, Any]: ...


@dataclass(frozen=True)
class TurnResult:
    """一次决策尝试的结果；无效输出也会留下记录。"""

    turn: dict[str, Any] | None
    cost: int
    invalid: bool = False
    text: str | None = None
    messages: tuple[dict[str, str], ...] = field(default_factory=tuple)
    engine: dict[str, Any] | None = None


_PROTOCOL = (
    "你是 Platoon 组织中的一个 agent。每次只输出一个 JSON 对象，不要输出其它文字。\n"
    "可用动作及参数：\n"
    "  delegate  {to, goal, acceptance}  向下级委派\n"
    "  report    {progress}              汇报进度\n"
    "  deliver   {status: success, ...} 或 {status: failure, reason}\n"
    "  reject    {reason}                打回下级交付\n"
    "  accept    {}                      验收下级交付\n"
    "  call_tool {tool, args}            调用被授权的工具\n"
    "  read_kb   {key}                   读取共享知识\n"
    "  write_kb  {key, value, base_version?}  写入共享知识（必须是 owner；带 base_version 时检测并发冲突）\n"
    "  publish   {channel, body}         向频道发布\n"
    "  collab_request {to, ask} 或 {capability, ask}  向任一其他 agent 或按能力发起平级协作请求（不转移责任）\n"
    "  collab_respond {decision, response?}  接受/拒绝触发本轮协作请求（accept/reject）\n"
    "  propose_evolution {field, content, evidence, rationale?}  基于自己的经验提出改进提案\n"
    "  hang      {}                      停止存活信号\n"
    "  spend     {amount}                消耗预算\n"
    "  wait      {}                      结束本轮"
)

_REQUIRED: dict[str, tuple[str, ...]] = {
    "delegate": ("to", "goal", "acceptance"),
    "report": ("progress",),
    "deliver": ("status",),
    "reject": ("reason",),
    "call_tool": ("tool",),
    "read_kb": ("key",),
    "write_kb": ("key",),
    "publish": ("channel",),
    "collab_request": ("ask",),
    "collab_respond": ("decision",),
    "spend": ("amount",),
}


class DecisionLoop:
    """把模型文本转成合法回合，并把 cost 交给调用方计费。"""

    def __init__(
        self,
        provider: LLMProvider,
        model: str,
        *,
        duty: str | None = None,
        tools: tuple[str, ...] = (),
        max_invalid_outputs: int = 2,
    ) -> None:
        self._provider = provider
        self._model = model
        self._duty = duty
        self._tools = tools
        self.max_invalid_outputs = max_invalid_outputs

    def check(self) -> None:
        self._provider.check(self._model)

    def build_messages(
        self,
        *,
        task: Any = None,
        observation: Any = None,
        progress: list[str] | None = None,
        rejection_reasons: list[str] | None = None,
        knowledge: list[dict[str, Any]] | None = None,
        experiences: list[dict[str, Any]] | None = None,
        last_action_result: dict[str, Any] | None = None,
        instruction: str | None = None,
    ) -> list[dict[str, str]]:
        system = [
            "你在 Platoon 组织中工作。",
            f"岗位职责：{self._duty or '（未声明）'}",
            f"已授权工具：{', '.join(self._tools) if self._tools else '（无）'}",
            _PROTOCOL,
        ]

        lines: list[str] = []
        snapshot = task.snapshot() if hasattr(task, "snapshot") else task
        if isinstance(snapshot, dict):
            lines.append(f"任务目标：{snapshot.get('goal', '')}")
            lines.append(f"验收标准：{snapshot.get('acceptance', '')}")
            task_progress = progress if progress is not None else snapshot.get("progress") or []
            if task_progress:
                lines.append("已汇报进度：")
                lines.extend(f"- {item}" for item in task_progress)
        elif progress:
            lines.append("已汇报进度：")
            lines.extend(f"- {item}" for item in progress)

        reasons = rejection_reasons or []
        if reasons:
            lines.append("历史打回原因：")
            lines.extend(f"- {reason}" for reason in reasons)

        if knowledge:
            lines.append("已读取共享知识：")
            lines.extend(
                f"- {item['key']} = {item['value']} (version {item['version']})" for item in knowledge
            )

        if experiences:
            lines.append("历史经验：")
            for item in experiences:
                label = KIND_LABELS.get(str(item.get("kind")), str(item.get("kind")))
                lines.append(
                    f"- [{label}] {item.get('summary', '')}"
                    f"（经验 {item.get('id', '')}，来自任务 {item.get('task', '')}）"
                )

        if last_action_result is not None:
            lines.append(f"上一个动作结果：{_dump(last_action_result)}")
        if instruction is not None:
            lines.append(f"人工指示：{instruction}")
        if observation is not None:
            lines.append(f"当前观察：{_dump(observation)}")

        return [
            {"role": "system", "content": "\n".join(system)},
            {"role": "user", "content": "\n".join(lines)},
        ]

    def decide(self, messages: list[dict[str, str]]) -> TurnResult:
        response = self._provider.complete(self._model, messages)
        text = str(response.get("text", ""))
        cost = int(response.get("cost", 0) or 0)
        turn = self.parse(text)
        engine = response.get("engine")
        return TurnResult(
            turn=turn,
            cost=cost,
            invalid=turn is None,
            text=text,
            messages=tuple(messages),
            engine=dict(engine) if isinstance(engine, dict) else None,
        )

    def parse(self, text: str) -> dict[str, Any] | None:
        try:
            payload = json.loads(text)
        except (TypeError, ValueError):
            return None
        if not isinstance(payload, dict):
            return None
        action = payload.get("action")
        if not isinstance(action, str) or action not in ACTION_NAMES:
            return None
        if action == "deliver" and payload.get("status") not in {"success", "failure"}:
            return None
        for field_name in _REQUIRED.get(action, ()):
            if field_name not in payload:
                return None
        return payload


def _dump(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(value)
