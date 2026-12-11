"""进程内发布订阅与 key 表达式匹配；将来替换为 Zenoh。"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Subscription:
    agent: str
    pattern: str


class ChannelBus:
    """按 key 表达式把消息投递给订阅了该频道的 agent。"""

    def __init__(self) -> None:
        self._subscriptions: list[Subscription] = []
        self._received: dict[str, list[dict[str, Any]]] = {}

    def subscribe(self, agent: str, pattern: str) -> None:
        self._subscriptions.append(Subscription(agent, pattern))

    def publish(self, channel: str, body: Any) -> list[str]:
        """投递一条消息，返回收到消息的 agent（按订阅注册顺序）。"""
        recipients: list[str] = []
        for subscription in self._subscriptions:
            if subscription.agent in recipients:
                continue
            if key_matches(subscription.pattern, channel):
                recipients.append(subscription.agent)

        for agent in recipients:
            self._received.setdefault(agent, []).append({"channel": channel, "body": copy.deepcopy(body)})
        return recipients

    def received(self, agent: str) -> list[dict[str, Any]]:
        return copy.deepcopy(self._received.get(agent, []))

    def received_all(self) -> dict[str, list[dict[str, Any]]]:
        return {agent: copy.deepcopy(items) for agent, items in self._received.items()}

    def subscriptions(self) -> list[Subscription]:
        return list(self._subscriptions)


def key_matches(pattern: str, channel: str) -> bool:
    """``/`` 分段；``*`` 匹配一段；``**`` 匹配零到多段。"""
    return _match(pattern.split("/"), channel.split("/"))


def _match(pattern: list[str], channel: list[str]) -> bool:
    if not pattern:
        return not channel
    head = pattern[0]
    if head == "**":
        return any(_match(pattern[1:], channel[index:]) for index in range(len(channel) + 1))
    if not channel:
        return False
    if head == "*" or head == channel[0]:
        return _match(pattern[1:], channel[1:])
    return False
