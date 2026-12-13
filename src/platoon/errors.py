"""错误类型、契约错误码与状态常量。

实现侧在这里维护与 ``tests/e2e/harness`` 一致的字面量，避免 ``src`` 反向依赖测试。
具体的抛出与转换逻辑由后续工作项实现。
"""

from __future__ import annotations


class PlatoonError(Exception):
    """对调用方可见的错误，``code`` 是稳定契约。"""

    def __init__(
        self,
        code: str,
        location: str | None = None,
        reason: str | None = None,
    ) -> None:
        self.code = code
        self.location = location
        self.reason = reason
        message = reason or code
        if location is not None:
            message = f"{message} ({location})"
        super().__init__(message)

    def to_dict(self) -> dict[str, str]:
        """返回稳定的机器可读错误信封；HTTP 渠道与调用方共用同一组字段。"""
        payload = {"error": self.code, "reason": self.reason or self.code}
        if self.location is not None:
            payload["location"] = self.location
        return payload


class InternalError(RuntimeError):
    """内部不变量被破坏；不对外暴露为契约错误。"""


class InvalidTransition(InternalError):
    """非法的任务状态转换。"""


# ---- 契约错误码 ---------------------------------------------------------
ERR_INVALID_ORG_SPEC = "invalid_org_spec"
ERR_MODEL_UNAVAILABLE = "model_unavailable"
ERR_NOT_DIRECT_SUBORDINATE = "not_direct_subordinate"
ERR_KB_NOT_FOUND = "kb_not_found"
ERR_KB_NOT_OWNER = "kb_not_owner"
ERR_TOOL_NOT_ALLOWED = "tool_not_allowed"
ERR_TASK_ALREADY_ENDED = "task_already_ended"
ERR_OUTSIDE_WORKSPACE = "outside_workspace"
ERR_INVALID_RECORDING = "invalid_recording"
ERR_REPLAY_DIVERGED = "replay_diverged"
# GA 加固：外部请求超过组织声明的限流阈值。
ERR_RATE_LIMITED = "rate_limited"
# HTTP 渠道（F-COMM-004）：请求格式错误、鉴权失败、未知路由与方法不允许。
ERR_INVALID_REQUEST = "invalid_request"
ERR_UNAUTHORIZED = "unauthorized"
ERR_NOT_FOUND = "not_found"
ERR_METHOD_NOT_ALLOWED = "method_not_allowed"
# 未捕获的服务端异常统一转成稳定的 500 信封，不向调用方泄露 traceback。
ERR_INTERNAL_ERROR = "internal_error"

# 设计第 19 节建议的内部扩展错误码。
ERR_INVALID_STATE = "invalid_state"
ERR_WORKSPACE_NOT_CONFIGURED = "workspace_not_configured"
ERR_FILE_NOT_FOUND = "file_not_found"
ERR_UNKNOWN_AGENT = "unknown_agent"
ERR_UNKNOWN_TASK = "unknown_task"

# 组织成员、角色权限、邀请与审计（P4）。
ERR_PERMISSION_DENIED = "permission_denied"
ERR_MEMBER_NOT_FOUND = "member_not_found"
ERR_MEMBER_EXISTS = "member_exists"
ERR_INVALID_MEMBER = "invalid_member"
ERR_INVALID_ROLE = "invalid_role"
ERR_LAST_OWNER = "last_owner"
ERR_INVITATION_NOT_FOUND = "invitation_not_found"
ERR_INVITATION_EXISTS = "invitation_exists"
ERR_INVITATION_NOT_PENDING = "invitation_not_pending"
ERR_INVITATION_EXPIRED = "invitation_expired"
ERR_INVALID_MEMBERSHIP = "invalid_membership"

CONTRACT_ERROR_CODES = frozenset(
    {
        ERR_INVALID_ORG_SPEC,
        ERR_MODEL_UNAVAILABLE,
        ERR_NOT_DIRECT_SUBORDINATE,
        ERR_KB_NOT_FOUND,
        ERR_KB_NOT_OWNER,
        ERR_TOOL_NOT_ALLOWED,
        ERR_TASK_ALREADY_ENDED,
        ERR_OUTSIDE_WORKSPACE,
        ERR_INVALID_RECORDING,
        ERR_REPLAY_DIVERGED,
        ERR_RATE_LIMITED,
        ERR_PERMISSION_DENIED,
        ERR_MEMBER_NOT_FOUND,
        ERR_MEMBER_EXISTS,
        ERR_INVALID_MEMBER,
        ERR_INVALID_ROLE,
        ERR_LAST_OWNER,
        ERR_INVITATION_NOT_FOUND,
        ERR_INVITATION_EXISTS,
        ERR_INVITATION_NOT_PENDING,
        ERR_INVITATION_EXPIRED,
        ERR_INVALID_MEMBERSHIP,
    }
)

# ---- 任务失败/取消原因 ---------------------------------------------------
REASON_BUDGET_EXHAUSTED = "budget_exhausted"
REASON_ASSIGNEE_LOST = "assignee_lost"
REASON_AGENT_SUSPENDED = "agent_suspended"
REASON_ORG_STOPPED = "org_stopped"
REASON_INVALID_OUTPUT = "invalid_output"
REASON_MODEL_UNAVAILABLE = "model_unavailable"
# GA 加固：agent 单轮执行抛出未捕获异常，任务失败后由重启钩子恢复。
REASON_AGENT_CRASHED = "agent_crashed"

# ---- 外部可见状态 -------------------------------------------------------
TASK_STATES = frozenset(
    {
        "accepted",
        "running",
        "delivered",
        "succeeded",
        "failed",
        "cancelled",
        "degraded",
        "awaiting_human",
    }
)
TERMINAL_TASK_STATES = frozenset({"succeeded", "failed", "cancelled"})

LIFE_STATES = frozenset({"unconfigured", "standby", "active", "suspended", "exited"})
SUPERVISOR_STATES = frozenset({"normal", "degraded", "awaiting_human"})

# ---- 动作与工具词表 -----------------------------------------------------
ACTION_NAMES = frozenset(
    {
        "delegate",
        "report",
        "deliver",
        "reject",
        "accept",
        "call_tool",
        "read_kb",
        "write_kb",
        "publish",
        "hang",
        "spend",
        "wait",
    }
)

TOOL_NAMES = frozenset({"read_file", "write_file", "run_tests"})
