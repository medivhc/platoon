"""组织成员、角色权限、邀请与审计日志（P4）。

成员是人类身份，不属于 ``spec.roles`` 里的 agent 角色。一个组织至少有一个
``owner``；没有在组织声明里显式写 ``members`` 时，运行时补一个名为 ``human``
的 owner，保持旧组织声明与既有 API 的行为不变。

权限矩阵是稳定契约：owner / admin / member 各有明确的动作集合，越权操作会
抛出 ``permission_denied``，并写入审计日志。成员与邀请保存到
``record_dir/members.json`` 快照；审计日志只追加，保存到
``record_dir/members.audit.jsonl``，支持按动作、成员、目标、结果与时间查询。

P75 把权限常量、数据模型、审计持久化与快照读写拆到同包私有模块；本模块保留
``MemberRegistry`` 与全部对外名字，导入路径和行为不变。
"""

from __future__ import annotations

import copy
import secrets
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ._membership_audit import AuditMixin
from ._membership_model import AUDIT_OUTCOMES as _AUDIT_OUTCOMES
from ._membership_model import INVITATION_STATUSES as _INVITATION_STATUSES
from ._membership_model import (
    Invitation,
    Member,
)
from ._membership_model import parse_time as _parse_time
from ._membership_model import utcnow as _utcnow
from ._membership_policy import ACTION_CANCEL_TASK as ACTION_CANCEL_TASK
from ._membership_policy import ACTION_DELETE_ORG as ACTION_DELETE_ORG
from ._membership_policy import (
    ACTION_INVITE_MEMBER,
    ACTION_LIST_INVITATIONS,
    ACTION_LIST_MEMBERS,
    ACTION_READ_AUDIT,
    ACTION_REMOVE_MEMBER,
    ACTION_REVOKE_INVITATION,
    ACTION_SET_MEMBER_ROLE,
    ACTION_VIEW_ORG,
    DEFAULT_ACTOR,
    MEMBER_ROLES,
    OWN_ONLY_ACTIONS,
    PERMISSION_MATRIX,
    ROLE_MEMBER,
    ROLE_OWNER,
    is_allowed,
)
from ._membership_policy import ACTION_MANAGE_ORG as ACTION_MANAGE_ORG
from ._membership_policy import ACTION_PUBLISH as ACTION_PUBLISH
from ._membership_policy import ACTION_READ_KB as ACTION_READ_KB
from ._membership_policy import ACTION_SUBMIT_TASK as ACTION_SUBMIT_TASK
from ._membership_policy import ACTION_TAKEOVER_TASK as ACTION_TAKEOVER_TASK
from ._membership_policy import ACTION_WRITE_KB as ACTION_WRITE_KB
from ._membership_policy import ALL_ACTIONS as ALL_ACTIONS
from ._membership_policy import ROLE_ADMIN as ROLE_ADMIN
from ._membership_store import file_lock, load_store, write_store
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


class MemberRegistry(AuditMixin):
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
        self._audit_fd = None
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
        return is_allowed(member.role, action, owner=owner, member_name=member.name)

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

    # ---- 审计写入入口 --------------------------------------------------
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

    # ---- 内部：种子与查询 ----------------------------------------------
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
        with file_lock(self._store):
            yield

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
        write_store(self._store, self._members, self._invitations)
        self._state_dirty = False
        self._fingerprint = self._current_fingerprint()

    def _load_store_locked(self) -> None:
        if self._store is None:
            return
        members, invitations, audit, previous_seq = load_store(
            self._store,
            invalid=self._invalid_store,
        )
        self._members = members
        self._invitations = invitations
        self._state_dirty = False
        if not self._audit_loaded:
            # 兼容旧格式：审计曾与成员状态一起写在 members.json。新格式渲染时
            # 会写空数组，真实审计在追加式 sidecar 中。
            self._audit = audit
            self._next_seq = previous_seq + 1
        self._fingerprint = self._current_fingerprint()

    def _invalid_store(self, reason: str) -> PlatoonError:
        location = str(self._store) if self._store is not None else None
        return PlatoonError(
            ERR_INVALID_MEMBERSHIP,
            location=location,
            reason=f"成员状态非法：{reason}",
        )
