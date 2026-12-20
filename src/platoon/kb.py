"""共享知识：单一写入者、版本号与并发写入冲突检测（F-STATE-003）。

写入方可以声明自己基于哪个版本修改（``base_version``）：条目在此期间被更新过时，
写入被拒绝并抛出 ``kb_version_conflict``，由调用方带上当前版本重读后重试，避免
“读-改-写”把别人的更新静默覆盖掉。不声明 ``base_version`` 时保持历史行为。
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .errors import ERR_KB_NOT_FOUND, ERR_KB_NOT_OWNER, ERR_KB_VERSION_CONFLICT, PlatoonError


@dataclass(frozen=True)
class KnowledgeEntry:
    value: Any
    version: int
    owner: str


class KnowledgeBase:
    """所有读写都在调度线程内完成，因此无需额外锁。"""

    def __init__(self, entries: Mapping[str, KnowledgeEntry] | None = None) -> None:
        self._entries: dict[str, KnowledgeEntry] = dict(entries or {})
        self._history: dict[str, list[dict[str, Any]]] = {}

    def get(self, key: str) -> KnowledgeEntry:
        try:
            return self._entries[key]
        except KeyError:
            raise PlatoonError(ERR_KB_NOT_FOUND, reason=f"未定义共享知识 {key}") from None

    def read(self, key: str) -> dict[str, Any]:
        return _entry_view(self.get(key))

    def write(
        self,
        key: str,
        value: Any,
        actor: str,
        *,
        base_version: int | None = None,
    ) -> KnowledgeEntry:
        current = self.get(key)
        if current.owner != actor:
            raise PlatoonError(ERR_KB_NOT_OWNER, reason=f"{actor} 不是共享知识 {key} 的 owner")
        if base_version is not None and base_version != current.version:
            raise PlatoonError(
                ERR_KB_VERSION_CONFLICT,
                reason=(
                    f"共享知识 {key} 已被更新到版本 {current.version}，写入声明的基准版本是 {base_version}"
                ),
            )
        updated = KnowledgeEntry(
            value=copy.deepcopy(value),
            version=current.version + 1,
            owner=current.owner,
        )
        self._entries[key] = updated
        return updated

    def snapshot(self) -> dict[str, dict[str, Any]]:
        return {key: _entry_view(entry) for key, entry in self._entries.items()}

    def record_read(self, agent: str, key: str, value: Any, version: int) -> None:
        self._history.setdefault(agent, []).append(
            {"key": key, "value": copy.deepcopy(value), "version": version}
        )

    def read_history(self, agent: str) -> list[dict[str, Any]]:
        return copy.deepcopy(self._history.get(agent, []))


def _entry_view(entry: KnowledgeEntry) -> dict[str, Any]:
    return {
        "value": copy.deepcopy(entry.value),
        "version": entry.version,
        "owner": entry.owner,
    }
