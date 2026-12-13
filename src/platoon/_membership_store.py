"""成员快照与锁文件的读写（P75 从 ``membership`` 拆出）。

``members.json`` 保存成员与邀请快照，写入使用同目录原子替换；跨进程互斥使用
``members.json.lock``。本模块只处理文件格式与锁，不持有业务状态。
"""

from __future__ import annotations

import copy
import json
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ._jsonio import write_json_atomic
from ._membership_model import AUDIT_OUTCOMES, STORE_VERSION, Invitation, Member
from ._membership_policy import ROLE_OWNER
from .errors import PlatoonError

try:  # pragma: no cover - Windows 没有 fcntl，退化为进程内锁
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]


def fingerprint_for(path: Path) -> tuple[int, int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size, stat.st_ino)


@contextmanager
def file_lock(store: Path | None) -> Iterator[None]:
    if store is None:
        yield
        return
    store.parent.mkdir(parents=True, exist_ok=True)
    lock_path = store.with_name(store.name + ".lock")
    with lock_path.open("a+", encoding="utf-8") as handle:
        if fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def load_store(
    store: Path,
    *,
    invalid: Callable[[str], PlatoonError],
) -> tuple[dict[str, Member], list[Invitation], list[dict[str, Any]], int]:
    """读取并校验 ``members.json``，返回成员、邀请、旧格式审计与最大 seq。"""
    try:
        data = json.loads(store.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise invalid(f"无法读取成员状态：{exc}") from exc
    if not isinstance(data, dict):
        raise invalid("成员状态顶层必须是对象")
    if data.get("version") != STORE_VERSION:
        raise invalid(f"不支持的成员状态版本：{data.get('version')!r}")

    raw_members = data.get("members")
    if not isinstance(raw_members, dict) or not raw_members:
        raise invalid("members 必须是非空对象")
    members: dict[str, Member] = {}
    for name, raw in raw_members.items():
        if not isinstance(raw, dict):
            raise invalid(f"成员 {name} 必须是对象")
        if raw.get("name") != name:
            raise invalid(f"成员 {name} 的 name 不一致")
        try:
            members[str(name)] = Member.from_dict(raw)
        except (AttributeError, ValueError) as exc:
            raise invalid(str(exc)) from exc
    if not any(member.role == ROLE_OWNER for member in members.values()):
        raise invalid("成员状态至少需要一个 owner")

    raw_invitations = data.get("invitations", [])
    if not isinstance(raw_invitations, list):
        raise invalid("invitations 必须是列表")
    invitations: list[Invitation] = []
    for raw in raw_invitations:
        if not isinstance(raw, dict):
            raise invalid("invitation 必须是对象")
        try:
            invitations.append(Invitation.from_dict(raw))
        except ValueError as exc:
            raise invalid(str(exc)) from exc

    raw_audit = data.get("audit", [])
    if not isinstance(raw_audit, list):
        raise invalid("audit 必须是列表")
    audit: list[dict[str, Any]] = []
    previous_seq = 0
    for raw in raw_audit:
        if not isinstance(raw, dict):
            raise invalid("审计条目必须是对象")
        seq = raw.get("seq")
        if isinstance(seq, bool) or not isinstance(seq, int) or seq <= previous_seq:
            raise invalid("审计条目的 seq 必须是递增整数")
        for field_name in ("at", "actor", "action", "outcome"):
            if not isinstance(raw.get(field_name), str):
                raise invalid(f"审计条目缺少字符串字段 {field_name}")
        if raw["outcome"] not in AUDIT_OUTCOMES:
            raise invalid(f"审计结果非法：{raw['outcome']!r}")
        audit.append(copy.deepcopy(raw))
        previous_seq = seq
    return members, invitations, audit, previous_seq


def write_store(
    store: Path,
    members: dict[str, Member],
    invitations: list[Invitation],
) -> None:
    store.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": STORE_VERSION,
        "members": {name: member.to_dict() for name, member in members.items()},
        "invitations": [invitation.to_dict() for invitation in invitations],
        "audit": [],
    }
    write_json_atomic(
        store,
        payload,
        tmp_name=f".{store.name}.{os.getpid()}.tmp",
        default=str,
    )
