"""组织成员、角色权限、邀请与审计日志（P4）。

成员是人类身份，不属于 ``spec.roles`` 里的 agent 角色。一个组织至少有一个
``owner``；没有在组织声明里显式写 ``members`` 时，运行时补一个名为 ``human``
的 owner，保持旧组织声明与既有 API 的行为不变。

权限矩阵是稳定契约：owner / admin / member 各有明确的动作集合，越权操作会
抛出 ``permission_denied``，并写入审计日志。成员与邀请保存到
``record_dir/members.json`` 快照；审计日志只追加，保存到
``record_dir/members.audit.jsonl``，支持按动作、成员、目标、结果与时间查询。
"""

from __future__ import annotations

import copy
import json
import os
import secrets
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .errors import (
    ERR_INVALID_MEMBER,
    ERR_INVALID_MEMBERSHIP,
    ERR_INVALID_REQUEST,
    ERR_INVALID_ROLE,
    ERR_INVITATION_EXISTS,
    ERR_INVITATION_EXPIRED,
    ERR_INVITATION_NOT_FOUND,
    ERR_INVITATION_NOT_PENDING,
    ERR_LAST_OWNER,
    ERR_MEMBER_EXISTS,
    ERR_MEMBER_NOT_FOUND,
    ERR_PERMISSION_DENIED,
    PlatoonError,
)

try:  # pragma: no cover - Windows 没有 fcntl，退化为进程内锁
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]


ROLE_OWNER = "owner"
ROLE_ADMIN = "admin"
ROLE_MEMBER = "member"
MEMBER_ROLES = frozenset({ROLE_OWNER, ROLE_ADMIN, ROLE_MEMBER})
DEFAULT_ACTOR = "human"

# 权限动作。字符串是审计日志与 CLI 的稳定名字，新增动作必须同步权限矩阵。
ACTION_VIEW_ORG = "org.view"
ACTION_MANAGE_ORG = "org.manage"
ACTION_DELETE_ORG = "org.delete"
ACTION_LIST_MEMBERS = "member.list"
ACTION_INVITE_MEMBER = "member.invite"
ACTION_REMOVE_MEMBER = "member.remove"
ACTION_SET_MEMBER_ROLE = "member.role"
ACTION_LIST_INVITATIONS = "invite.list"
ACTION_REVOKE_INVITATION = "invite.revoke"
ACTION_READ_AUDIT = "audit.read"
ACTION_SUBMIT_TASK = "task.submit"
ACTION_CANCEL_TASK = "task.cancel"
ACTION_TAKEOVER_TASK = "task.takeover"
ACTION_PUBLISH = "channel.publish"
ACTION_READ_KB = "kb.read"
ACTION_WRITE_KB = "kb.write"

ALL_ACTIONS = frozenset(
    {
        ACTION_VIEW_ORG,
        ACTION_MANAGE_ORG,
        ACTION_DELETE_ORG,
        ACTION_LIST_MEMBERS,
        ACTION_INVITE_MEMBER,
        ACTION_REMOVE_MEMBER,
        ACTION_SET_MEMBER_ROLE,
        ACTION_LIST_INVITATIONS,
        ACTION_REVOKE_INVITATION,
        ACTION_READ_AUDIT,
        ACTION_SUBMIT_TASK,
        ACTION_CANCEL_TASK,
        ACTION_TAKEOVER_TASK,
        ACTION_PUBLISH,
        ACTION_READ_KB,
        ACTION_WRITE_KB,
    }
)

# owner 可以做所有事；admin 管理成员、邀请、审计与任务，但不能再授权 owner；
# member 只能查看、提交任务、发布、读知识，以及取消自己发起的任务。
PERMISSION_MATRIX: dict[str, frozenset[str]] = {
    ROLE_OWNER: ALL_ACTIONS,
    ROLE_ADMIN: frozenset(
        {
            ACTION_VIEW_ORG,
            ACTION_LIST_MEMBERS,
            ACTION_INVITE_MEMBER,
            ACTION_REMOVE_MEMBER,
            ACTION_LIST_INVITATIONS,
            ACTION_REVOKE_INVITATION,
            ACTION_READ_AUDIT,
            ACTION_SUBMIT_TASK,
            ACTION_CANCEL_TASK,
            ACTION_TAKEOVER_TASK,
            ACTION_PUBLISH,
            ACTION_READ_KB,
            ACTION_WRITE_KB,
        }
    ),
    ROLE_MEMBER: frozenset(
        {
            ACTION_VIEW_ORG,
            ACTION_LIST_MEMBERS,
            ACTION_SUBMIT_TASK,
            ACTION_PUBLISH,
            ACTION_READ_KB,
        }
    ),
}

# member 可以取消自己发起的任务；矩阵本身不授予任意任务取消权。
OWN_ONLY_ACTIONS = frozenset({ACTION_CANCEL_TASK})

_INVITATION_STATUSES = frozenset({"pending", "accepted", "revoked", "expired"})
_AUDIT_OUTCOMES = frozenset({"ok", "denied", "rejected"})
_STORE_VERSION = 1


def _utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _parse_time(value: str) -> datetime:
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
    joined_at: str = field(default_factory=_utcnow)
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
            joined_at = _utcnow()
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
    created_at: str = field(default_factory=_utcnow)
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
        if status not in _INVITATION_STATUSES:
            raise ValueError(f"邀请 {token} 的状态非法：{status!r}")
        created_at = data.get("created_at")
        if not isinstance(created_at, str) or not created_at:
            created_at = _utcnow()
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


class _Fd:
    """可重复关闭的文件描述符持有者。

    用 ``__del__`` 而不是 ``weakref.finalize`` 兜底释放：后者会为每个
    ``MemberRegistry`` 注册一个 finalizer，在快照发布等高频路径上制造可观测的
    GC 停顿（基准里表现为每隔一个样本多出约 60µs）。``_Fd`` 只持有整数，
    不构成引用环，引用计数归零即可关闭。
    """

    def __init__(self, fd: int) -> None:
        self.fd: int | None = fd

    def close(self) -> None:
        fd, self.fd = self.fd, None
        if fd is not None:
            with suppress(OSError):
                os.close(fd)

    def __del__(self) -> None:
        self.close()


class MemberRegistry:
    """成员、邀请与审计的唯一状态；可选保存到 ``record_dir``。

    成员与邀请写入 ``members.json`` 快照；审计写入只追加的
    ``members.audit.jsonl``。所有公开变更都在文件锁内完成“重新读取 → 修改 →
    原子写入/追加”，因此独立的 ``platoon members`` / ``platoon invite`` /
    ``platoon audit`` 命令与运行中的组织可以共享同一份成员状态。
    """

    def __init__(
        self,
        seed: Mapping[str, Mapping[str, Any]] | None = None,
        *,
        store: Path | None = None,
        default_owner: str = DEFAULT_ACTOR,
        now: Any = None,
    ) -> None:
        self._lock = threading.RLock()
        self._store = Path(store) if store is not None else None
        self._audit_path = (
            self._store.with_name(f"{self._store.stem}.audit.jsonl") if self._store is not None else None
        )
        self._default_owner = default_owner
        self._now = now or _utcnow
        self._members = self._seed_members(seed or {}, default_owner)
        self._invitations: list[Invitation] = []
        self._audit: list[dict[str, Any]] = []
        self._next_seq = 1
        self._audit_offset = 0
        self._audit_fingerprint: tuple[int, int, int] | None = None
        self._audit_written_seq = 0
        self._audit_loaded = False
        self._audit_fd: _Fd | None = None
        self._state_dirty = False
        self._fingerprint = self._current_fingerprint()
        if self._store is not None:
            with self._file_lock():
                if self._store.exists():
                    self._load_store_locked()
                    self._load_audit_locked(initial=True)
                else:
                    self._audit_loaded = True

    # ---- 查询 ----------------------------------------------------------
    @property
    def store_path(self) -> Path | None:
        return self._store

    @property
    def default_actor(self) -> str:
        with self._read():
            return self._default_actor_locked()

    @property
    def member_count(self) -> int:
        with self._read():
            return len(self._members)

    def members(self, *, actor: str | None = None) -> dict[str, dict[str, Any]]:
        """返回按名字排序的成员表；所有成员都可以查看。"""
        self.require(actor, ACTION_LIST_MEMBERS)
        with self._read():
            return {name: self._members[name].to_dict() for name in sorted(self._members)}

    def members_page(
        self,
        *,
        actor: str | None = None,
        role: str | None = None,
        query: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> dict[str, Any]:
        """按角色/关键字筛选并分页返回成员；``limit=None`` 表示不分页。

        返回 ``items`` / ``total`` / ``limit`` / ``offset`` / ``next_offset``，
        便于 CLI 与 HTTP 渠道用同一份契约消费成员名册。
        """
        self.require(actor, ACTION_LIST_MEMBERS)
        if role is not None and role not in MEMBER_ROLES:
            raise PlatoonError(ERR_INVALID_REQUEST, reason=f"未知成员角色：{role}")
        if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0):
            raise PlatoonError(ERR_INVALID_REQUEST, reason="limit 必须是正整数")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise PlatoonError(ERR_INVALID_REQUEST, reason="offset 必须是非负整数")
        if query is not None and not isinstance(query, str):
            raise PlatoonError(ERR_INVALID_REQUEST, reason="query 必须是字符串")

        with self._read():
            items = [self._members[name].to_dict() for name in sorted(self._members)]
        if role is not None:
            items = [item for item in items if item["role"] == role]
        if query is not None and query.strip():
            needle = query.strip().casefold()
            items = [
                item
                for item in items
                if needle in item["name"].casefold()
                or (item.get("display_name") and needle in str(item["display_name"]).casefold())
            ]
        total = len(items)
        page = items[offset:] if limit is None else items[offset : offset + limit]
        next_offset = offset + len(page) if limit is not None and offset + len(page) < total else None
        return {
            "items": page,
            "total": total,
            "limit": limit,
            "offset": offset,
            "next_offset": next_offset,
        }

    def member(self, name: str, *, actor: str | None = None) -> dict[str, Any]:
        self.require(actor, ACTION_LIST_MEMBERS, target=name)
        with self._read():
            try:
                return self._members[name].to_dict()
            except KeyError:
                raise PlatoonError(ERR_MEMBER_NOT_FOUND, reason=f"未定义成员 {name}") from None

    def role_of(self, name: str) -> str:
        with self._read():
            try:
                return self._members[name].role
            except KeyError:
                raise PlatoonError(ERR_MEMBER_NOT_FOUND, reason=f"未定义成员 {name}") from None

    def permission_matrix(self, *, actor: str | None = None) -> dict[str, Any]:
        self.require(actor, ACTION_VIEW_ORG)
        return {
            "roles": {role: sorted(actions) for role, actions in PERMISSION_MATRIX.items()},
            "own_only": sorted(OWN_ONLY_ACTIONS),
        }

    def invitation(self, token: str) -> dict[str, Any]:
        """用 token 查询邀请；token 本身是接受凭证，不要求调用者先成为成员。"""
        with self._read():
            invitation = self._invitation_by_token_locked(token)
            if invitation is None:
                raise PlatoonError(ERR_INVITATION_NOT_FOUND, reason=f"未定义邀请 {token}")
            return self._public_invitation_dict_locked(invitation)

    def list_invitations(
        self,
        *,
        actor: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        self.require(actor, ACTION_LIST_INVITATIONS)
        if status is not None and status not in _INVITATION_STATUSES:
            raise PlatoonError(ERR_INVALID_REQUEST, reason=f"未知邀请状态：{status}")
        with self._read():
            invitations: list[dict[str, Any]] = []
            for invitation in self._invitations:
                # pending 邀请过期后无需等到 accept 才可见；查询返回有效状态，
                # 真正落盘为 expired 仍由 accept 完成。
                effective = self._effective_invitation_status_locked(invitation)
                if status is None or effective == status:
                    invitations.append(self._public_invitation_dict_locked(invitation))
            invitations.sort(key=lambda item: (item["created_at"], item["token"]))
            return invitations

    def audit_log(
        self,
        *,
        actor: str | None = None,
        action: str | None = None,
        actor_filter: str | None = None,
        target: str | None = None,
        outcome: str | None = None,
        since: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """查询审计日志；``actor`` 是查询者，``actor_filter`` 过滤被审计成员。"""
        self.require(actor, ACTION_READ_AUDIT)
        if outcome is not None and outcome not in _AUDIT_OUTCOMES:
            raise PlatoonError(ERR_INVALID_REQUEST, reason=f"未知审计结果：{outcome}")
        if limit is not None and (isinstance(limit, bool) or limit <= 0):
            raise PlatoonError(ERR_INVALID_REQUEST, reason="limit 必须是正整数")
        since_time = None
        if since is not None:
            try:
                since_time = _parse_time(since)
            except ValueError as exc:
                raise PlatoonError(ERR_INVALID_REQUEST, reason=f"since 不是合法时间：{since}") from exc

        with self._read():
            self._refresh_audit_locked()
            entries = [copy.deepcopy(entry) for entry in self._audit]
        selected: list[dict[str, Any]] = []
        for entry in entries:
            if action is not None and entry.get("action") != action:
                continue
            if actor_filter is not None and entry.get("actor") != actor_filter:
                continue
            if target is not None and entry.get("target") != target:
                continue
            if outcome is not None and entry.get("outcome") != outcome:
                continue
            if since_time is not None:
                try:
                    at = _parse_time(str(entry.get("at", "")))
                except ValueError:
                    continue
                if at < since_time:
                    continue
            selected.append(entry)
        if limit is not None:
            selected = selected[-limit:]
        return selected

    # ---- 权限 ----------------------------------------------------------
    def require(
        self,
        actor: str | None,
        action: str,
        *,
        owner: str | None = None,
        target: str | None = None,
        detail: Mapping[str, Any] | None = None,
    ) -> str:
        """检查成员是否有权执行动作；越权时写审计并抛 ``permission_denied``。

        ``owner`` 是资源发起者，用于 member “只能取消自己任务”的例外。
        ``detail`` 会合并进越权审计，便于记录被拒绝的请求参数（如目标角色）。
        """
        with self._read():
            actor_name = self._resolve_locked(actor)
            member = self._members[actor_name]
            allowed = self._allowed_locked(member, action, owner)
            role = member.role
        if not allowed:
            audit_detail: dict[str, Any] = {"role": role, "owner": owner}
            if detail:
                audit_detail.update(dict(detail))
            self.record(
                actor_name,
                action,
                target,
                outcome="denied",
                detail=audit_detail,
            )
            raise PlatoonError(
                ERR_PERMISSION_DENIED,
                reason=f"成员 {actor_name}（{role}）无权执行 {action}",
            )
        return actor_name

    def _allowed_locked(self, member: Member, action: str, owner: str | None) -> bool:
        if action in PERMISSION_MATRIX[member.role]:
            return True
        return action in OWN_ONLY_ACTIONS and owner == member.name

    # ---- 邀请与成员管理 -------------------------------------------------
    def invite(
        self,
        name: str,
        role: str = ROLE_MEMBER,
        *,
        actor: str | None = None,
        ttl_seconds: float | None = None,
    ) -> dict[str, Any]:
        actor_name = self.require(actor, ACTION_INVITE_MEMBER, target=name)
        self._validate_name(name)
        self._validate_role(role)
        if ttl_seconds is not None and ttl_seconds <= 0:
            raise PlatoonError(ERR_INVALID_REQUEST, reason="ttl_seconds 必须大于 0")

        with self._transaction():
            inviter = self._members.get(actor_name)
            if inviter is None:
                raise PlatoonError(ERR_MEMBER_NOT_FOUND, reason=f"未定义成员 {actor_name}")
            if role == ROLE_OWNER and inviter.role != ROLE_OWNER:
                self._reject(
                    actor_name,
                    ACTION_INVITE_MEMBER,
                    name,
                    ERR_PERMISSION_DENIED,
                    f"成员 {actor_name}（{inviter.role}）不能邀请 owner",
                )
            if name in self._members:
                self._reject(
                    actor_name,
                    ACTION_INVITE_MEMBER,
                    name,
                    ERR_MEMBER_EXISTS,
                    f"成员 {name} 已存在",
                )
            if any(
                invitation.name == name and invitation.status == "pending" for invitation in self._invitations
            ):
                self._reject(
                    actor_name,
                    ACTION_INVITE_MEMBER,
                    name,
                    ERR_INVITATION_EXISTS,
                    f"成员 {name} 已有待接受邀请",
                )
            created_at = self._now()
            expires_at = None
            if ttl_seconds is not None:
                expires_at = datetime.fromtimestamp(
                    _parse_time(created_at).timestamp() + ttl_seconds,
                    tz=UTC,
                ).isoformat(timespec="seconds")
            invitation = Invitation(
                token=self._new_token_locked(),
                name=name,
                role=role,
                invited_by=actor_name,
                created_at=created_at,
                expires_at=expires_at,
            )
            self._invitations.append(invitation)
            self._state_dirty = True
            self._append_audit(
                actor_name,
                ACTION_INVITE_MEMBER,
                name,
                "ok",
                {"role": role, "expires_at": expires_at},
            )
            return self._public_invitation_dict_locked(invitation)

    def accept_invitation(self, token: str, *, actor: str | None = None) -> dict[str, Any]:
        """用邀请 token 接受邀请；token 本身就是凭证，不要求先成为成员。"""
        with self._transaction():
            invitation = self._invitation_by_token_locked(token)
            if invitation is None:
                self._append_audit(
                    actor or "system",
                    "member.accept",
                    None,
                    "rejected",
                    {"reason": "invitation_not_found"},
                )
                raise PlatoonError(ERR_INVITATION_NOT_FOUND, reason=f"未定义邀请 {token}")
            if invitation.status != "pending":
                reason = "invitation_expired" if invitation.status == "expired" else "invitation_not_pending"
                self._append_audit(
                    actor or invitation.name,
                    "member.accept",
                    invitation.name,
                    "rejected",
                    {"reason": reason, "status": invitation.status},
                )
                if invitation.status == "expired":
                    raise PlatoonError(ERR_INVITATION_EXPIRED, reason=f"邀请 {token} 已过期")
                raise PlatoonError(
                    ERR_INVITATION_NOT_PENDING,
                    reason=f"邀请 {token} 的状态是 {invitation.status}",
                )
            if self._is_expired_locked(invitation):
                invitation.status = "expired"
                self._state_dirty = True
                self._append_audit(
                    invitation.name,
                    "member.accept",
                    invitation.name,
                    "rejected",
                    {"reason": "invitation_expired"},
                )
                raise PlatoonError(ERR_INVITATION_EXPIRED, reason=f"邀请 {token} 已过期")
            if actor is not None and actor != invitation.name:
                self._append_audit(
                    actor,
                    "member.accept",
                    invitation.name,
                    "denied",
                    {"reason": "invitation_name_mismatch"},
                )
                raise PlatoonError(
                    ERR_PERMISSION_DENIED,
                    reason=f"邀请属于 {invitation.name}，不能由 {actor} 接受",
                )
            if invitation.name in self._members:
                self._append_audit(
                    invitation.name,
                    "member.accept",
                    invitation.name,
                    "rejected",
                    {"reason": "member_exists"},
                )
                raise PlatoonError(ERR_MEMBER_EXISTS, reason=f"成员 {invitation.name} 已存在")

            member = Member(
                name=invitation.name,
                role=invitation.role,
                joined_at=self._now(),
                invited_by=invitation.invited_by,
            )
            self._members[member.name] = member
            invitation.status = "accepted"
            invitation.accepted_at = member.joined_at
            self._state_dirty = True
            self._append_audit(
                member.name,
                "member.accept",
                member.name,
                "ok",
                {"role": member.role, "invited_by": invitation.invited_by},
            )
            return member.to_dict()

    def revoke_invitation(self, token: str, *, actor: str | None = None) -> dict[str, Any]:
        actor_name = self.require(actor, ACTION_REVOKE_INVITATION)
        with self._transaction():
            invitation = self._invitation_by_token_locked(token)
            if invitation is None:
                raise PlatoonError(ERR_INVITATION_NOT_FOUND, reason=f"未定义邀请 {token}")
            if invitation.status != "pending":
                self._reject(
                    actor_name,
                    ACTION_REVOKE_INVITATION,
                    invitation.name,
                    ERR_INVITATION_NOT_PENDING,
                    f"邀请 {token} 的状态是 {invitation.status}",
                )
            invitation.status = "revoked"
            invitation.revoked_by = actor_name
            self._state_dirty = True
            self._append_audit(
                actor_name,
                ACTION_REVOKE_INVITATION,
                invitation.name,
                "ok",
                {"role": invitation.role},
            )
            return invitation.to_dict()

    def remove(self, name: str, *, actor: str | None = None) -> dict[str, Any]:
        actor_name = self.require(actor, ACTION_REMOVE_MEMBER, target=name)
        with self._transaction():
            target = self._members.get(name)
            if target is None:
                raise PlatoonError(ERR_MEMBER_NOT_FOUND, reason=f"未定义成员 {name}")
            acting = self._members.get(actor_name)
            if acting is None:
                raise PlatoonError(ERR_MEMBER_NOT_FOUND, reason=f"未定义成员 {actor_name}")
            if target.role == ROLE_OWNER and acting.role != ROLE_OWNER:
                self._reject(
                    actor_name,
                    ACTION_REMOVE_MEMBER,
                    name,
                    ERR_PERMISSION_DENIED,
                    f"成员 {actor_name}（{acting.role}）不能移除 owner",
                )
            if target.role == ROLE_OWNER and self._owner_count_locked() <= 1:
                self._reject(
                    actor_name,
                    ACTION_REMOVE_MEMBER,
                    name,
                    ERR_LAST_OWNER,
                    "组织至少需要保留一个 owner",
                )
            del self._members[name]
            self._state_dirty = True
            self._append_audit(
                actor_name,
                ACTION_REMOVE_MEMBER,
                name,
                "ok",
                {"role": target.role},
            )
            return target.to_dict()

    def set_role(self, name: str, role: str, *, actor: str | None = None) -> dict[str, Any]:
        actor_name = self.require(
            actor,
            ACTION_SET_MEMBER_ROLE,
            target=name,
            detail={"requested_role": role},
        )
        with self._transaction():
            target = self._members.get(name)
            if target is None:
                raise PlatoonError(ERR_MEMBER_NOT_FOUND, reason=f"未定义成员 {name}")
            if role not in MEMBER_ROLES:
                self._reject(
                    actor_name,
                    ACTION_SET_MEMBER_ROLE,
                    name,
                    ERR_INVALID_ROLE,
                    f"未知成员角色：{role}",
                    {"requested_role": role, "from": target.role},
                )
            if target.role == ROLE_OWNER and role != ROLE_OWNER and self._owner_count_locked() <= 1:
                self._reject(
                    actor_name,
                    ACTION_SET_MEMBER_ROLE,
                    name,
                    ERR_LAST_OWNER,
                    "组织至少需要保留一个 owner",
                    {"from": target.role, "to": role},
                )
            previous = target.role
            target.role = role
            self._state_dirty = True
            self._append_audit(
                actor_name,
                ACTION_SET_MEMBER_ROLE,
                name,
                "ok",
                {"from": previous, "to": role},
            )
            return target.to_dict()

    # ---- 审计写入 ------------------------------------------------------
    def record(
        self,
        actor: str | None,
        action: str,
        target: str | None = None,
        *,
        outcome: str = "ok",
        detail: Mapping[str, Any] | None = None,
    ) -> None:
        """记录一条已经发生的动作（供任务、频道等上层复用）。"""
        if outcome not in _AUDIT_OUTCOMES:
            raise ValueError(f"未知审计结果：{outcome}")
        with self._transaction():
            actor_name = actor or self._default_actor_locked()
            self._append_audit(actor_name, action, target, outcome, detail)

    def record_system(
        self,
        action: str,
        target: str | None = None,
        detail: Mapping[str, Any] | None = None,
    ) -> None:
        self.record("system", action, target, detail=detail)

    # ---- 内部：种子与持久化 --------------------------------------------
    def _seed_members(
        self,
        seed: Mapping[str, Mapping[str, Any]],
        default_owner: str,
    ) -> dict[str, Member]:
        if not seed:
            return {
                default_owner: Member(
                    name=default_owner,
                    role=ROLE_OWNER,
                    display_name="Human",
                )
            }
        members: dict[str, Member] = {}
        for name, raw in seed.items():
            self._validate_name(name)
            role = raw.get("role")
            if role not in MEMBER_ROLES:
                raise PlatoonError(
                    ERR_INVALID_MEMBER,
                    reason=f"成员 {name} 的角色必须是 owner/admin/member",
                )
            display_name = raw.get("display_name")
            if display_name is not None and not isinstance(display_name, str):
                raise PlatoonError(ERR_INVALID_MEMBER, reason=f"成员 {name} 的 display_name 非法")
            members[name] = Member(
                name=name,
                role=role,
                display_name=display_name,
            )
        if not any(member.role == ROLE_OWNER for member in members.values()):
            raise PlatoonError(ERR_INVALID_MEMBER, reason="组织至少需要一个 owner")
        return members

    def _default_actor_locked(self) -> str:
        default = self._members.get(self._default_owner)
        if default is not None and default.role == ROLE_OWNER:
            return default.name
        for name, member in self._members.items():
            if member.role == ROLE_OWNER:
                return name
        raise PlatoonError(ERR_INVALID_MEMBER, reason="组织没有 owner")

    def _resolve_locked(self, actor: str | None) -> str:
        if actor is None or actor == "":
            return self._default_actor_locked()
        if actor not in self._members:
            raise PlatoonError(ERR_MEMBER_NOT_FOUND, reason=f"未定义成员 {actor}")
        return actor

    def _owner_count_locked(self) -> int:
        return sum(1 for member in self._members.values() if member.role == ROLE_OWNER)

    def _invitation_by_token_locked(self, token: str) -> Invitation | None:
        for invitation in self._invitations:
            if invitation.token == token:
                return invitation
        return None

    def _effective_invitation_status_locked(self, invitation: Invitation) -> str:
        if invitation.status == "pending" and self._is_expired_locked(invitation):
            return "expired"
        return invitation.status

    def _public_invitation_dict_locked(self, invitation: Invitation) -> dict[str, Any]:
        """对外返回有效状态与接受页路径；持久化仍使用 ``to_dict`` 的原始状态。"""
        item = invitation.to_dict()
        item["status"] = self._effective_invitation_status_locked(invitation)
        item["accept_path"] = f"/invitations/{invitation.token}"
        return item

    def _is_expired_locked(self, invitation: Invitation) -> bool:
        if invitation.expires_at is None:
            return False
        try:
            return _parse_time(invitation.expires_at) <= _parse_time(self._now())
        except ValueError:
            return True

    def _new_token_locked(self) -> str:
        while True:
            token = "inv_" + secrets.token_urlsafe(18)
            if self._invitation_by_token_locked(token) is None:
                return token

    @staticmethod
    def _validate_name(name: str) -> None:
        if not isinstance(name, str) or not name.strip() or any(char.isspace() for char in name):
            raise PlatoonError(
                ERR_INVALID_MEMBER,
                reason=f"成员名必须是非空且不含空白的字符串：{name!r}",
            )
        if len(name) > 64:
            raise PlatoonError(ERR_INVALID_MEMBER, reason="成员名不能超过 64 个字符")

    @staticmethod
    def _validate_role(role: str) -> None:
        if role not in MEMBER_ROLES:
            raise PlatoonError(ERR_INVALID_ROLE, reason=f"未知成员角色：{role}")

    def _append_audit(
        self,
        actor: str,
        action: str,
        target: str | None,
        outcome: str,
        detail: Mapping[str, Any] | None = None,
    ) -> None:
        entry: dict[str, Any] = {
            "seq": self._next_seq,
            "at": self._now(),
            "actor": actor,
            "action": action,
            "target": target,
            "outcome": outcome,
        }
        if detail is not None:
            entry["detail"] = copy.deepcopy(dict(detail))
        self._audit.append(entry)
        self._next_seq += 1

    def _reject(
        self,
        actor: str,
        action: str,
        target: str | None,
        code: str,
        reason: str,
        detail: Mapping[str, Any] | None = None,
    ) -> None:
        self._append_audit(actor, action, target, "rejected", detail)
        raise PlatoonError(code, reason=reason)

    # ---- 内部：锁与文件 -------------------------------------------------
    @contextmanager
    def _read(self) -> Iterator[None]:
        # 读取只依赖内存状态与原子替换后的快照；文件锁留给写入路径。
        # 这样高频权限检查不必为每次 ``require`` 打开/加锁锁文件。
        with self._lock:
            self._refresh_members_locked()
            yield

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        with self._lock, self._file_lock():
            self._refresh_locked()
            try:
                yield
            finally:
                self._save_locked()

    @contextmanager
    def _file_lock(self) -> Iterator[None]:
        if self._store is None:
            yield
            return
        self._store.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self._store.with_name(self._store.name + ".lock")
        with lock_path.open("a+", encoding="utf-8") as handle:
            if fcntl is not None:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                if fcntl is not None:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    @staticmethod
    def _fingerprint_for(path: Path) -> tuple[int, int, int] | None:
        try:
            stat = path.stat()
        except OSError:
            return None
        return (stat.st_mtime_ns, stat.st_size, stat.st_ino)

    def _current_fingerprint(self) -> tuple[int, int, int] | None:
        if self._store is None:
            return None
        return self._fingerprint_for(self._store)

    def _refresh_locked(self) -> None:
        self._refresh_members_locked()
        self._refresh_audit_locked()

    def _refresh_members_locked(self) -> None:
        fingerprint = self._current_fingerprint()
        if fingerprint is not None and fingerprint != self._fingerprint:
            self._load_store_locked()

    def _save_locked(self) -> None:
        if self._store is None:
            return
        self._flush_audit_locked()
        if not self._state_dirty and self._store.exists():
            # 纯审计动作只追加 sidecar，不再重写成员/邀请快照。
            return
        self._store.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": _STORE_VERSION,
            "members": {name: member.to_dict() for name, member in self._members.items()},
            "invitations": [invitation.to_dict() for invitation in self._invitations],
            "audit": [],
        }
        tmp = self._store.with_name(f".{self._store.name}.{os.getpid()}.tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        tmp.replace(self._store)
        self._state_dirty = False
        self._fingerprint = self._current_fingerprint()

    def _load_store_locked(self) -> None:
        if self._store is None:
            return
        try:
            data = json.loads(self._store.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise self._invalid_store(f"无法读取成员状态：{exc}") from exc
        if not isinstance(data, dict):
            raise self._invalid_store("成员状态顶层必须是对象")
        if data.get("version") != _STORE_VERSION:
            raise self._invalid_store(f"不支持的成员状态版本：{data.get('version')!r}")

        raw_members = data.get("members")
        if not isinstance(raw_members, dict) or not raw_members:
            raise self._invalid_store("members 必须是非空对象")
        members: dict[str, Member] = {}
        for name, raw in raw_members.items():
            if not isinstance(raw, dict):
                raise self._invalid_store(f"成员 {name} 必须是对象")
            if raw.get("name") != name:
                raise self._invalid_store(f"成员 {name} 的 name 不一致")
            try:
                members[str(name)] = Member.from_dict(raw)
            except (AttributeError, ValueError) as exc:
                raise self._invalid_store(str(exc)) from exc
        if not any(member.role == ROLE_OWNER for member in members.values()):
            raise self._invalid_store("成员状态至少需要一个 owner")

        raw_invitations = data.get("invitations", [])
        if not isinstance(raw_invitations, list):
            raise self._invalid_store("invitations 必须是列表")
        invitations: list[Invitation] = []
        for raw in raw_invitations:
            if not isinstance(raw, dict):
                raise self._invalid_store("invitation 必须是对象")
            try:
                invitations.append(Invitation.from_dict(raw))
            except ValueError as exc:
                raise self._invalid_store(str(exc)) from exc

        raw_audit = data.get("audit", [])
        if not isinstance(raw_audit, list):
            raise self._invalid_store("audit 必须是列表")
        audit: list[dict[str, Any]] = []
        previous_seq = 0
        for raw in raw_audit:
            if not isinstance(raw, dict):
                raise self._invalid_store("审计条目必须是对象")
            seq = raw.get("seq")
            if isinstance(seq, bool) or not isinstance(seq, int) or seq <= previous_seq:
                raise self._invalid_store("审计条目的 seq 必须是递增整数")
            for field_name in ("at", "actor", "action", "outcome"):
                if not isinstance(raw.get(field_name), str):
                    raise self._invalid_store(f"审计条目缺少字符串字段 {field_name}")
            if raw["outcome"] not in _AUDIT_OUTCOMES:
                raise self._invalid_store(f"审计结果非法：{raw['outcome']!r}")
            audit.append(copy.deepcopy(raw))
            previous_seq = seq

        self._members = members
        self._invitations = invitations
        self._state_dirty = False
        if not self._audit_loaded:
            # 兼容旧格式：审计曾与成员状态一起写在 members.json。新格式渲染时
            # 会写空数组，真实审计在追加式 sidecar 中。
            self._audit = audit
            self._next_seq = previous_seq + 1
        self._fingerprint = self._current_fingerprint()

    def _load_audit_locked(self, *, initial: bool = False) -> None:
        if self._audit_path is None:
            self._audit_loaded = True
            return
        fingerprint = self._fingerprint_for(self._audit_path)
        if fingerprint is None:
            if self._audit_fingerprint is not None:
                self._audit_offset = 0
                self._audit_fingerprint = None
                self._audit_written_seq = 0
                self._close_audit_fd_locked()
            self._audit_loaded = True
            return
        if initial and fingerprint[1] == 0:
            # 旧快照可能带着审计条目。空 sidecar 先让位给旧数据，随后一次性
            # 迁移到追加式日志。
            self._audit_offset = 0
            self._audit_fingerprint = fingerprint
            self._audit_written_seq = 0
            self._audit_loaded = True
            self._flush_audit_locked()
            return

        previous_fingerprint = self._audit_fingerprint
        replaced = previous_fingerprint is None or (
            fingerprint[2] != previous_fingerprint[2] or fingerprint[1] < self._audit_offset
        )
        if initial or replaced:
            self._close_audit_fd_locked()
            entries, offset = self._read_audit_file_locked(0, previous_seq=0)
            merged = {entry["seq"]: entry for entry in self._audit}
            merged.update({entry["seq"]: entry for entry in entries})
            self._audit = [merged[seq] for seq in sorted(merged)]
            self._audit_written_seq = entries[-1]["seq"] if entries else 0
            self._next_seq = max(merged) + 1 if merged else 1
            self._audit_offset = offset
            self._audit_fingerprint = fingerprint
            file_seqs = {entry["seq"] for entry in entries}
            if any(seq not in file_seqs for seq in merged):
                # 旧快照、sidecar 重建或轮转后条目可能交错；按 seq 重排一次。
                self._rewrite_audit_locked()
            else:
                self._flush_audit_locked()
        elif fingerprint == previous_fingerprint:
            # 文件仍是上次写入后的状态：没有其它进程追加，直接复用内存审计，
            # 避免每次任务动作都重新打开并读取 sidecar。
            self._audit_loaded = True
            return
        else:
            entries, offset = self._read_audit_file_locked(
                self._audit_offset,
                previous_seq=self._audit_written_seq,
            )
            if entries:
                merged = {entry["seq"]: entry for entry in self._audit}
                merged.update({entry["seq"]: entry for entry in entries})
                self._audit = [merged[seq] for seq in sorted(merged)]
                self._audit_written_seq = max(self._audit_written_seq, entries[-1]["seq"])
                self._next_seq = max(merged) + 1
            self._audit_offset = offset
            self._audit_fingerprint = fingerprint
        self._audit_loaded = True

    def _refresh_audit_locked(self) -> None:
        self._load_audit_locked()

    def _close_audit_fd_locked(self) -> None:
        if self._audit_fd is not None:
            self._audit_fd.close()
            self._audit_fd = None

    def _ensure_audit_fd_locked(self) -> _Fd:
        holder = self._audit_fd
        if holder is not None and holder.fd is not None:
            return holder
        path = self._audit_path
        if path is None:
            raise RuntimeError("审计路径未配置")
        path.parent.mkdir(parents=True, exist_ok=True)
        holder = _Fd(os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o644))
        self._audit_fd = holder
        return holder

    def _flush_audit_locked(self) -> None:
        if self._audit_path is None:
            return
        # ``_audit`` 始终按 seq 升序，``_audit_written_seq`` 单调递增；
        # 从尾部取未落盘条目即可，避免每次追加都扫描整份历史审计。
        pending: list[dict[str, Any]] = []
        for entry in reversed(self._audit):
            if entry["seq"] <= self._audit_written_seq:
                break
            pending.append(entry)
        pending.reverse()
        if not pending:
            return
        holder = self._ensure_audit_fd_locked()
        fd = holder.fd
        assert fd is not None
        stat = os.fstat(fd)
        if stat.st_size > self._audit_offset:
            # 崩溃可能留下半行；只回退到最后一个完整条目，避免污染后续 JSONL。
            os.ftruncate(fd, self._audit_offset)
        elif stat.st_size < self._audit_offset:
            self._audit_offset = stat.st_size
        payload = b"".join(
            json.dumps(entry, ensure_ascii=False, default=str, sort_keys=True).encode("utf-8") + b"\n"
            for entry in pending
        )
        written = 0
        while written < len(payload):
            written += os.write(fd, payload[written:])
        stat = os.fstat(fd)
        self._audit_offset = stat.st_size
        self._audit_fingerprint = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        self._audit_written_seq = pending[-1]["seq"]

    def _rewrite_audit_locked(self) -> None:
        if self._audit_path is None:
            return
        self._close_audit_fd_locked()
        self._audit_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._audit_path.with_name(f".{self._audit_path.name}.{os.getpid()}.tmp")
        try:
            with tmp.open("w", encoding="utf-8") as handle:
                for entry in self._audit:
                    line = json.dumps(entry, ensure_ascii=False, default=str, sort_keys=True)
                    handle.write(line + "\n")
            tmp.replace(self._audit_path)
        finally:
            if tmp.exists():
                tmp.unlink()
        stat = self._audit_path.stat()
        self._audit_offset = stat.st_size
        self._audit_fingerprint = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        self._audit_written_seq = self._audit[-1]["seq"] if self._audit else 0

    def _read_audit_file_locked(
        self,
        start: int,
        *,
        previous_seq: int,
    ) -> tuple[list[dict[str, Any]], int]:
        if self._audit_path is None:
            return [], start
        try:
            with self._audit_path.open("rb") as handle:
                handle.seek(start)
                data = handle.read()
        except OSError as exc:
            raise self._invalid_audit(f"无法读取审计日志：{exc}") from exc
        entries: list[dict[str, Any]] = []
        consumed = 0
        for raw_line in data.split(b"\n")[:-1]:
            consumed += len(raw_line) + 1
            if not raw_line.strip():
                continue
            try:
                payload = json.loads(raw_line.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise self._invalid_audit(f"审计日志条目不是合法 JSON：{exc}") from exc
            entry = self._validate_audit_entry(payload, previous_seq)
            entries.append(entry)
            previous_seq = entry["seq"]
        return entries, start + consumed

    def _validate_audit_entry(self, raw: Any, previous_seq: int) -> dict[str, Any]:
        if not isinstance(raw, dict):
            raise self._invalid_audit("审计条目必须是对象")
        seq = raw.get("seq")
        if isinstance(seq, bool) or not isinstance(seq, int) or seq <= previous_seq:
            raise self._invalid_audit("审计条目的 seq 必须是递增整数")
        for field_name in ("at", "actor", "action", "outcome"):
            if not isinstance(raw.get(field_name), str):
                raise self._invalid_audit(f"审计条目缺少字符串字段 {field_name}")
        if raw["outcome"] not in _AUDIT_OUTCOMES:
            raise self._invalid_audit(f"审计结果非法：{raw['outcome']!r}")
        return copy.deepcopy(raw)

    def _invalid_store(self, reason: str) -> PlatoonError:
        location = str(self._store) if self._store is not None else None
        return PlatoonError(
            ERR_INVALID_MEMBERSHIP,
            location=location,
            reason=f"成员状态非法：{reason}",
        )

    def _invalid_audit(self, reason: str) -> PlatoonError:
        location = str(self._audit_path) if self._audit_path is not None else None
        return PlatoonError(
            ERR_INVALID_MEMBERSHIP,
            location=location,
            reason=f"审计日志非法：{reason}",
        )
