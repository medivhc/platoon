"""预算账本：按 agent 记录 used / limit 与用量明细，扣费后立即判定失效。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .errors import ERR_UNKNOWN_AGENT, PlatoonError


@dataclass
class BudgetLedger:
    limit: int
    used: int = 0
    model_calls: int = 0
    model_cost: int = 0
    spend: int = 0

    def charge(self, amount: int) -> bool:
        """通用扣费并返回“是否已耗尽”；保留给旧调用方。"""
        self.used += amount
        return self.is_exhausted()

    def charge_model(self, amount: int) -> bool:
        """记一次真实模型调用（即使成本为 0 也计数）。"""
        self.model_calls += 1
        self.model_cost += amount
        self.used += amount
        return self.is_exhausted()

    def charge_spend(self, amount: int) -> bool:
        """记一次显式 ``spend`` 动作。"""
        self.spend += amount
        self.used += amount
        return self.is_exhausted()

    def is_exhausted(self) -> bool:
        return self.used >= self.limit

    def snapshot(self) -> dict[str, int]:
        """兼容既有契约：只暴露 used / limit。"""
        return {"used": self.used, "limit": self.limit}

    def detail(self) -> dict[str, int | float]:
        """预算与用量明细（F-BUDGET-004）。"""
        remaining = max(self.limit - self.used, 0)
        utilization = self.used / self.limit if self.limit > 0 else 0.0
        return {
            "used": self.used,
            "limit": self.limit,
            "remaining": remaining,
            "model_calls": self.model_calls,
            "model_cost": self.model_cost,
            "spend": self.spend,
            "utilization": utilization,
        }


class BudgetBook:
    """每个 agent 一份账本。"""

    def __init__(self, limits: Mapping[str, int]) -> None:
        self._ledgers: dict[str, BudgetLedger] = {
            agent: BudgetLedger(limit) for agent, limit in limits.items()
        }

    def charge(self, agent: str, amount: int) -> bool:
        return self._ledger(agent).charge(amount)

    def charge_model(self, agent: str, amount: int) -> bool:
        return self._ledger(agent).charge_model(amount)

    def charge_spend(self, agent: str, amount: int) -> bool:
        return self._ledger(agent).charge_spend(amount)

    def is_exhausted(self, agent: str) -> bool:
        return self._ledger(agent).is_exhausted()

    def for_agent(self, agent: str) -> dict[str, int]:
        return self._ledger(agent).snapshot()

    def detail_for_agent(self, agent: str) -> dict[str, int | float]:
        return self._ledger(agent).detail()

    def total(self) -> dict[str, int]:
        return {
            "used": sum(ledger.used for ledger in self._ledgers.values()),
            "limit": sum(ledger.limit for ledger in self._ledgers.values()),
        }

    def detail_total(self) -> dict[str, int | float]:
        used = sum(ledger.used for ledger in self._ledgers.values())
        limit = sum(ledger.limit for ledger in self._ledgers.values())
        return {
            "used": used,
            "limit": limit,
            "remaining": max(limit - used, 0),
            "model_calls": sum(ledger.model_calls for ledger in self._ledgers.values()),
            "model_cost": sum(ledger.model_cost for ledger in self._ledgers.values()),
            "spend": sum(ledger.spend for ledger in self._ledgers.values()),
            "utilization": used / limit if limit > 0 else 0.0,
        }

    def _ledger(self, agent: str) -> BudgetLedger:
        try:
            return self._ledgers[agent]
        except KeyError:
            raise PlatoonError(ERR_UNKNOWN_AGENT, reason=f"未定义角色 {agent}") from None
