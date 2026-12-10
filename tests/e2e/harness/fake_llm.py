"""替身大模型：e2e 测试里代替真实的模型服务。

与 ScriptedModel 的区别：
  - ScriptedModel 直接给出动作，跳过 agent 的思考循环，用来测"组织怎么运转"。
  - FakeLLM 以文本应答，被测系统要走完整的 agent 循环：组织上下文 → 调用模型 →
    解析输出 → 执行或重试 → 计费。用来测"agent 怎么干活"（FEATURES.md 第 13 节）。

被测系统通过 LLMProvider 接口调用模型（见 harness.py）：
  check(model)                 启动时检查模型可用；不可用则抛出异常
  complete(model, messages)    返回 {"text": str, "cost": int}
    messages 是 [{"role": "system"|"user"|"assistant", "content": str}, ...]

模型输出协议（被测系统需遵守）：
  模型的 text 是一个 JSON 对象，字段与 ScriptedModel 的回合相同，
  例如 {"action": "deliver", "status": "success", "artifact": "login.py"}。
  无法解析为 JSON、或 action 不在动作词表里，都算"无效输出"（F-AGENT-008）。
"""

from __future__ import annotations

import json
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any


class ModelUnavailable(RuntimeError):
    def __init__(self, model: str):
        super().__init__(f"模型不可用：{model}")
        self.model = model


def reply(action: str, cost: int = 1, **params: Any) -> dict[str, Any]:
    """一次合法的模型应答。"""
    return {"text": json.dumps({"action": action, **params}, ensure_ascii=False), "cost": cost}


def garbage(text: str = "我想想……先这样吧", cost: int = 1) -> dict[str, Any]:
    """一次无法解读为动作的模型应答。"""
    return {"text": text, "cost": cost}


@dataclass
class FakeLLM:
    """按模型名排队的应答，并记录每次请求。"""

    _replies: dict[str, deque] = field(default_factory=lambda: defaultdict(deque))
    _down: set[str] = field(default_factory=set)
    requests: list[dict[str, Any]] = field(default_factory=list)

    # ---- 测试侧 ----------------------------------------------------------
    def answer(self, model: str, *replies: dict[str, Any]) -> FakeLLM:
        self._replies[model].extend(replies)
        return self

    def unavailable(self, model: str) -> FakeLLM:
        self._down.add(model)
        return self

    def requests_for(self, model: str) -> list[dict[str, Any]]:
        return [r for r in self.requests if r["model"] == model]

    def prompt_text(self, request: dict[str, Any]) -> str:
        """一次请求里所有消息拼成的文本，便于断言上下文里有什么。"""
        return "\n".join(m["content"] for m in request["messages"])

    # ---- 被测系统侧（LLMProvider） ----------------------------------------
    def check(self, model: str) -> None:
        if model in self._down:
            raise ModelUnavailable(model)

    def complete(self, model: str, messages: list[dict[str, str]]) -> dict[str, Any]:
        if model in self._down:
            raise ModelUnavailable(model)
        self.requests.append({"model": model, "messages": messages})
        queue = self._replies.get(model)
        if not queue:
            # 没有更多应答：让 agent 结束本轮
            return {"text": json.dumps({"action": "wait"}), "cost": 0}
        return queue.popleft()
