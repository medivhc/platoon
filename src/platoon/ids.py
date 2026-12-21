"""每个 Org 私有的确定性 ID 生成器：t1,t2…；m1,m2…；e1,e2…。"""

from __future__ import annotations


class IdGenerator:
    """按前缀递增的确定性计数器。"""

    def __init__(self, prefix: str, start: int = 1) -> None:
        self._prefix = prefix
        self._next = start

    def next(self) -> str:
        value = f"{self._prefix}{self._next}"
        self._next += 1
        return value

    def peek(self) -> int:
        return self._next


class Ids:
    """一个 Org 实例共享的三类 ID 生成器。"""

    def __init__(self) -> None:
        self._tasks = IdGenerator("t")
        self._messages = IdGenerator("m")
        self._events = IdGenerator("e")
        self._collabs = IdGenerator("c")

    def next_task(self) -> str:
        return self._tasks.next()

    def next_message(self) -> str:
        return self._messages.next()

    def next_event(self) -> str:
        return self._events.next()

    def next_collab(self) -> str:
        return self._collabs.next()
