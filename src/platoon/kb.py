"""共享知识：单一写入者与版本号。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class KnowledgeEntry:
    value: Any
    version: int
    owner: str


class KnowledgeBase:
    """所有读写都在调度线程内完成，因此无需额外锁。"""

    def __init__(self, entries: Mapping[str, KnowledgeEntry] | None = None) -> None:
        raise NotImplementedError("KnowledgeBase 尚未实现")

    def get(self, key: str) -> KnowledgeEntry:
        raise NotImplementedError("KnowledgeBase.get 尚未实现")

    def read(self, key: str) -> dict[str, Any]:
        raise NotImplementedError("KnowledgeBase.read 尚未实现")

    def write(self, key: str, value: Any, actor: str) -> KnowledgeEntry:
        raise NotImplementedError("KnowledgeBase.write 尚未实现")

    def snapshot(self) -> dict[str, dict[str, Any]]:
        raise NotImplementedError("KnowledgeBase.snapshot 尚未实现")

    def record_read(self, agent: str, key: str, value: Any, version: int) -> None:
        raise NotImplementedError("KnowledgeBase.record_read 尚未实现")

    def read_history(self, agent: str) -> list[dict[str, Any]]:
        raise NotImplementedError("KnowledgeBase.read_history 尚未实现")
