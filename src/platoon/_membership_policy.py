"""成员角色、权限动作与权限矩阵（P75 从 ``membership`` 拆出）。

权限矩阵是对外稳定契约：``owner`` / ``admin`` / ``member`` 的动作集合与
``OWN_ONLY_ACTIONS`` 的名字都会出现在审计日志、CLI 与 HTTP 响应里。拆分模块
只改变代码位置，不改变任何常量或判断结果。
"""

from __future__ import annotations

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


def is_allowed(role: str, action: str, *, owner: str | None, member_name: str) -> bool:
    """返回角色是否有权执行动作；``member_name`` 用于 own-only 例外。"""
    if action in PERMISSION_MATRIX[role]:
        return True
    return action in OWN_ONLY_ACTIONS and owner == member_name
