"""成员与邀请的数据模型、时间与状态常量（P75 从 ``membership`` 拆出）。

``Member`` / ``Invitation`` 的字段、``to_dict`` / ``from_dict`` 校验与旧快照
兼容行为保持原样；``membership`` 会重新导出这些名字，外部导入路径不变。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from ._membership_policy import MEMBER_ROLES

INVITATION_STATUSES = frozenset({"pending", "accepted", "revoked", "expired"})
AUDIT_OUTCOMES = frozenset({"ok", "denied", "rejected"})
STORE_VERSION = 1


def utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def parse_time(value: str) -> datetime:
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


@dataclass
class Member:
    name: str
    role: str
    display_name: str | None = None
    joined_at: str = field(default_factory=utcnow)
    invited_by: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "role": self.role,
            "display_name": self.display_name,
            "joined_at": self.joined_at,
            "invited_by": self.invited_by,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Member:
        name = data.get("name")
        role = data.get("role")
        if not isinstance(name, str) or not name:
            raise ValueError("成员缺少 name")
        if role not in MEMBER_ROLES:
            raise ValueError(f"成员 {name} 的角色非法：{role!r}")
        display_name = data.get("display_name")
        if display_name is not None and not isinstance(display_name, str):
            raise ValueError(f"成员 {name} 的 display_name 必须是字符串或 null")
        joined_at = data.get("joined_at")
        if not isinstance(joined_at, str) or not joined_at:
            joined_at = utcnow()
        invited_by = data.get("invited_by")
        if invited_by is not None and not isinstance(invited_by, str):
            raise ValueError(f"成员 {name} 的 invited_by 必须是字符串或 null")
        return cls(
            name=name,
            role=role,
            display_name=display_name,
            joined_at=joined_at,
            invited_by=invited_by,
        )


@dataclass
class Invitation:
    token: str
    name: str
    role: str
    invited_by: str
    created_at: str = field(default_factory=utcnow)
    expires_at: str | None = None
    status: str = "pending"
    accepted_at: str | None = None
    revoked_by: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "token": self.token,
            "name": self.name,
            "role": self.role,
            "invited_by": self.invited_by,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "status": self.status,
            "accepted_at": self.accepted_at,
            "revoked_by": self.revoked_by,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Invitation:
        token = data.get("token")
        name = data.get("name")
        role = data.get("role")
        invited_by = data.get("invited_by")
        if not isinstance(token, str) or not token:
            raise ValueError("邀请缺少 token")
        if not isinstance(name, str) or not name:
            raise ValueError(f"邀请 {token} 缺少 name")
        if role not in MEMBER_ROLES:
            raise ValueError(f"邀请 {token} 的角色非法：{role!r}")
        if not isinstance(invited_by, str) or not invited_by:
            raise ValueError(f"邀请 {token} 缺少 invited_by")
        status = data.get("status", "pending")
        if status not in INVITATION_STATUSES:
            raise ValueError(f"邀请 {token} 的状态非法：{status!r}")
        created_at = data.get("created_at")
        if not isinstance(created_at, str) or not created_at:
            created_at = utcnow()
        expires_at = data.get("expires_at")
        if expires_at is not None and not isinstance(expires_at, str):
            raise ValueError(f"邀请 {token} 的 expires_at 必须是字符串或 null")
        accepted_at = data.get("accepted_at")
        if accepted_at is not None and not isinstance(accepted_at, str):
            raise ValueError(f"邀请 {token} 的 accepted_at 必须是字符串或 null")
        revoked_by = data.get("revoked_by")
        if revoked_by is not None and not isinstance(revoked_by, str):
            raise ValueError(f"邀请 {token} 的 revoked_by 必须是字符串或 null")
        return cls(
            token=token,
            name=name,
            role=role,
            invited_by=invited_by,
            created_at=created_at,
            expires_at=expires_at,
            status=status,
            accepted_at=accepted_at,
            revoked_by=revoked_by,
        )
