"""自我改进提案（F-EVO-002）：基于自己的经验记录带版本号的进化提案。

提案只记录，不改变角色职责、工具授权、汇报关系或预算，也不会立即生效；
是否生效由后续回归门禁决定。条目的内容只依赖动作参数与已有经验库，因此
回放与对比可以确定性地重建同一份提案库。
"""

from __future__ import annotations

import copy
from typing import Any

from .errors import ERR_INVALID_REQUEST, ERR_UNKNOWN_AGENT, PlatoonError
from .experience import ExperienceBook

EVOLUTION_FIELDS = ("duty", "habit")
EVOLUTION_STATUS = "proposed"


def select_evolutions(
    entries: list[dict[str, Any]], agent: str | None, roles: Any
) -> list[dict[str, Any]]:
    """返回提案深拷贝；不传 agent 返回全部，未知角色抛 unknown_agent。"""
    if agent is None:
        return copy.deepcopy(entries)
    if agent not in roles:
        raise PlatoonError(ERR_UNKNOWN_AGENT, reason=f"未定义角色 {agent}")
    return [copy.deepcopy(entry) for entry in entries if entry["agent"] == agent]


class EvolutionBook:
    """按创建顺序保存全组织的提案；版本号按 agent 独立递增。"""

    def __init__(self) -> None:
        self._entries: list[dict[str, Any]] = []
        self._next_id = 1
        self._versions: dict[str, int] = {}

    def propose(
        self,
        agent: str,
        *,
        field: Any,
        content: Any,
        evidence: Any,
        rationale: Any = None,
        experiences: ExperienceBook,
    ) -> dict[str, Any]:
        """校验并记录一份提案；非法参数抛 ``invalid_request`` 且无副作用。"""
        if field not in EVOLUTION_FIELDS:
            raise _invalid("field 必须是 duty 或 habit")
        if not isinstance(content, str) or not content.strip():
            raise _invalid("content 必须是非空字符串")
        if rationale is not None and (not isinstance(rationale, str) or not rationale.strip()):
            raise _invalid("rationale 必须是非空字符串或 null")
        if not isinstance(evidence, list) or not evidence:
            raise _invalid("evidence 必须是非空经验 ID 列表")
        seen: set[str] = set()
        owned = {
            entry["id"]: entry["agent"]
            for entry in experiences.snapshot()
        }
        for item in evidence:
            if not isinstance(item, str) or not item.strip():
                raise _invalid("evidence 只能包含经验 ID 字符串")
            if item in seen:
                raise _invalid(f"evidence 含重复经验 ID {item}")
            seen.add(item)
            if item not in owned:
                raise _invalid(f"经验 {item} 不存在")
            if owned[item] != agent:
                raise _invalid(f"经验 {item} 不属于 {agent}")

        version = self._versions.get(agent, 0) + 1
        proposal = {
            "id": f"p{self._next_id}",
            "agent": agent,
            "version": version,
            "field": field,
            "content": content,
            "rationale": rationale,
            "evidence": list(evidence),
            "status": EVOLUTION_STATUS,
        }
        self._next_id += 1
        self._versions[agent] = version
        self._entries.append(proposal)
        return copy.deepcopy(proposal)

    def snapshot(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._entries)


def _invalid(reason: str) -> PlatoonError:
    return PlatoonError(ERR_INVALID_REQUEST, reason=reason)
