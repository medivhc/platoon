"""LLM 决策循环：上下文、调用、解析、重试；返回回合与 cost。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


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
        raise NotImplementedError("DecisionLoop 尚未实现")

    def check(self) -> None:
        raise NotImplementedError("DecisionLoop.check 尚未实现")

    def build_messages(
        self,
        *,
        task: Any = None,
        observation: Any = None,
        progress: list[str] | None = None,
        rejection_reasons: list[str] | None = None,
        knowledge: list[dict[str, Any]] | None = None,
        last_action_result: dict[str, Any] | None = None,
        instruction: str | None = None,
    ) -> list[dict[str, str]]:
        raise NotImplementedError("DecisionLoop.build_messages 尚未实现")

    def decide(self, messages: list[dict[str, str]]) -> TurnResult:
        raise NotImplementedError("DecisionLoop.decide 尚未实现")

    def parse(self, text: str) -> dict[str, Any] | None:
        raise NotImplementedError("DecisionLoop.parse 尚未实现")
