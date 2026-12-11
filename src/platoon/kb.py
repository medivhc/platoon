"""共享知识：单一写入者与版本号。"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .errors import ERR_KB_NOT_FOUND, ERR_KB_NOT_OWNER, PlatoonError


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

    def write(self, key: str, value: Any, actor: str) -> KnowledgeEntry:
        current = self.get(key)
        if current.owner != actor:
            raise PlatoonError(ERR_KB_NOT_OWNER, reason=f"{actor} 不是共享知识 {key} 的 owner")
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
