"""预算账本：按 agent 记录 used / limit，扣费后立即判定失效。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .errors import ERR_UNKNOWN_AGENT, PlatoonError


@dataclass
class BudgetLedger:
    limit: int
    used: int = 0

    def charge(self, amount: int) -> bool:
        """扣费并返回“是否已耗尽”。"""
        self.used += amount
        return self.is_exhausted()

    def is_exhausted(self) -> bool:
        return self.used >= self.limit

    def snapshot(self) -> dict[str, int]:
        return {"used": self.used, "limit": self.limit}


class BudgetBook:
    """每个 agent 一份账本。"""

    def __init__(self, limits: Mapping[str, int]) -> None:
        self._ledgers: dict[str, BudgetLedger] = {
            agent: BudgetLedger(limit) for agent, limit in limits.items()
        }

    def charge(self, agent: str, amount: int) -> bool:
        return self._ledger(agent).charge(amount)

    def is_exhausted(self, agent: str) -> bool:
        return self._ledger(agent).is_exhausted()

    def for_agent(self, agent: str) -> dict[str, int]:
        return self._ledger(agent).snapshot()

    def total(self) -> dict[str, int]:
        return {
            "used": sum(ledger.used for ledger in self._ledgers.values()),
            "limit": sum(ledger.limit for ledger in self._ledgers.values()),
        }

    def _ledger(self, agent: str) -> BudgetLedger:
        try:
            return self._ledgers[agent]
        except KeyError:
            raise PlatoonError(ERR_UNKNOWN_AGENT, reason=f"未定义角色 {agent}") from None
