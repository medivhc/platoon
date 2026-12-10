"""每个 Org 私有的确定性 ID 生成器：t1,t2…；m1,m2…；e1,e2…。"""

from __future__ import annotations


class IdGenerator:
    """按前缀递增的确定性计数器。"""

    def __init__(self, prefix: str, start: int = 1) -> None:
        raise NotImplementedError("IdGenerator 尚未实现")

    def next(self) -> str:
        raise NotImplementedError("IdGenerator.next 尚未实现")

    def peek(self) -> int:
        raise NotImplementedError("IdGenerator.peek 尚未实现")


class Ids:
    """一个 Org 实例共享的三类 ID 生成器。"""

    def __init__(self) -> None:
        raise NotImplementedError("Ids 尚未实现")

    def next_task(self) -> str:
        raise NotImplementedError("Ids.next_task 尚未实现")

    def next_message(self) -> str:
        raise NotImplementedError("Ids.next_message 尚未实现")

    def next_event(self) -> str:
        raise NotImplementedError("Ids.next_event 尚未实现")
