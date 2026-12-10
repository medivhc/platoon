"""预算账本：按 agent 记录 used / limit，扣费后立即判定失效。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass
class BudgetLedger:
    limit: int
    used: int = 0

    def charge(self, amount: int) -> bool:
        """扣费并返回“是否已耗尽”。"""
        raise NotImplementedError("BudgetLedger.charge 尚未实现")

    def is_exhausted(self) -> bool:
        raise NotImplementedError("BudgetLedger.is_exhausted 尚未实现")

    def snapshot(self) -> dict[str, int]:
        raise NotImplementedError("BudgetLedger.snapshot 尚未实现")


class BudgetBook:
    """每个 agent 一份账本。"""

    def __init__(self, limits: Mapping[str, int]) -> None:
        raise NotImplementedError("BudgetBook 尚未实现")

    def charge(self, agent: str, amount: int) -> bool:
        raise NotImplementedError("BudgetBook.charge 尚未实现")

    def is_exhausted(self, agent: str) -> bool:
        raise NotImplementedError("BudgetBook.is_exhausted 尚未实现")

    def for_agent(self, agent: str) -> dict[str, int]:
        raise NotImplementedError("BudgetBook.for_agent 尚未实现")

    def total(self) -> dict[str, int]:
        raise NotImplementedError("BudgetBook.total 尚未实现")
