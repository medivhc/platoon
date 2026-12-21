"""平级协作请求（F-COLLAB-001）：请求生命周期与超时状态。

协作请求不转移任务责任、不创建子任务；它挂在发起方的当前任务上，结果作为任务
追溯链的一部分出现在任务快照的 ``collaborations`` 列表里。本模块只保存内部
截止时间与状态，绝对时间不会进入任何对外快照，保证录制/回放确定性。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any

from .errors import COLLAB_STATUSES, ERR_INVALID_STATE, PlatoonError

REASON_DECLINED = "declined"
REASON_TIMEOUT = "timeout"


@dataclass
class CollabRequest:
    id: str
    task: str
    requester: str
    target: str
    ask: str
    timeout_s: float
    deadline: float
    status: str = "pending"
    response: str | None = None
    reason: str | None = None

    def snapshot(self) -> dict[str, Any]:
        return copy.deepcopy(
            {
                "id": self.id,
                "task": self.task,
                "from": self.requester,
                "to": self.target,
                "ask": self.ask,
                "status": self.status,
                "response": self.response,
                "reason": self.reason,
                "timeout_s": self.timeout_s,
            }
        )


class CollabTable:
    """只由调度线程写入的协作请求表。"""

    def __init__(self) -> None:
        self._requests: dict[str, CollabRequest] = {}

    def create(
        self,
        *,
        request_id: str,
        task: str,
        requester: str,
        target: str,
        ask: str,
        timeout_s: float,
        now: float,
    ) -> CollabRequest:
        request = CollabRequest(
            id=request_id,
            task=task,
            requester=requester,
            target=target,
            ask=ask,
            timeout_s=timeout_s,
            deadline=now + timeout_s,
        )
        self._requests[request_id] = request
        return request

    def get(self, request_id: str) -> CollabRequest:
        try:
            return self._requests[request_id]
        except KeyError:
            raise PlatoonError(ERR_INVALID_STATE, reason=f"未知协作请求 {request_id}") from None

    def find(self, request_id: str) -> CollabRequest | None:
        return self._requests.get(request_id)

    def pending(self) -> list[CollabRequest]:
        return [request for request in self._requests.values() if request.status == "pending"]

    def due(self, now: float) -> list[CollabRequest]:
        return [
            request
            for request in self._requests.values()
            if request.status == "pending" and request.deadline <= now
        ]

    def mark(
        self,
        request_id: str,
        *,
        status: str,
        response: str | None,
        reason: str | None,
    ) -> CollabRequest:
        if status not in COLLAB_STATUSES:
            raise ValueError(f"未知协作请求状态 {status!r}")
        request = self.get(request_id)
        request.status = status
        request.response = response
        request.reason = reason
        return request
