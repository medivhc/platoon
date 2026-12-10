"""进程内发布订阅与 key 表达式匹配；将来替换为 Zenoh。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Subscription:
    agent: str
    pattern: str


class ChannelBus:
    """按 key 表达式把消息投递给订阅了该频道的 agent。"""

    def __init__(self) -> None:
        raise NotImplementedError("ChannelBus 尚未实现")

    def subscribe(self, agent: str, pattern: str) -> None:
        raise NotImplementedError("ChannelBus.subscribe 尚未实现")

    def publish(self, channel: str, body: Any) -> list[str]:
        """投递一条消息，返回收到消息的 agent（按订阅注册顺序）。"""
        raise NotImplementedError("ChannelBus.publish 尚未实现")

    def received(self, agent: str) -> list[dict[str, Any]]:
        raise NotImplementedError("ChannelBus.received 尚未实现")

    def subscriptions(self) -> list[Subscription]:
        raise NotImplementedError("ChannelBus.subscriptions 尚未实现")


def key_matches(pattern: str, channel: str) -> bool:
    """``/`` 分段；``*`` 匹配一段；``**`` 匹配零到多段。"""
    raise NotImplementedError("key_matches 尚未实现")
