"""I3/I4 重派入口的请求解析与任务构造。

nexus-ui 驾驶舱与 watchtower-go 巡检器约定向 platoon ``POST /api/redispatch``
发送 ``work_package``（必填）以及可选的 ``reason``、``service``、``detail``；
可选 ``to`` 指定承接角色，未给出时交给组织声明的根角色，生成一条正常可查询、
可录制回放的任务，使重派不只是记录一条通知。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

DEFAULT_ACCEPTANCE = "重派工作包已处理并回报结果"


@dataclass(frozen=True)
class RedispatchRequest:
    work_package: str
    reason: str = ""
    service: str = ""
    detail: str = ""
    to: str | None = None


def parse_redispatch(payload: Mapping[str, Any]) -> RedispatchRequest:
    """校验 ``/api/redispatch`` 请求体；非法时抛 ``ValueError`` 带稳定原因。"""
    work_package = payload.get("work_package")
    if not isinstance(work_package, str) or not work_package.strip():
        raise ValueError("work_package 必须是非空字符串")
    fields: dict[str, str] = {}
    for key in ("reason", "service", "detail"):
        value = payload.get(key)
        if value is None:
            fields[key] = ""
        elif not isinstance(value, str):
            raise ValueError(f"{key} 必须是字符串")
        else:
            fields[key] = value.strip()
    target = payload.get("to")
    if target is not None and (not isinstance(target, str) or not target.strip()):
        raise ValueError("to 必须是非空角色名")
    return RedispatchRequest(
        work_package=work_package.strip(),
        to=target.strip() if isinstance(target, str) else None,
        **fields,
    )


def task_goal(request: RedispatchRequest) -> str:
    """把重派请求转成任务目标；保留工作包与故障上下文供承接角色排查。"""
    parts = [f"重派工作包 {request.work_package}"]
    if request.reason:
        parts.append(f"原因：{request.reason}")
    if request.service:
        parts.append(f"服务：{request.service}")
    if request.detail:
        parts.append(f"详情：{request.detail}")
    return "；".join(parts)
