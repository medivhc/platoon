"""错误类型、契约错误码与状态常量。

实现侧在这里维护与 ``tests/e2e/harness`` 一致的字面量，避免 ``src`` 反向依赖测试。
错误码目录是 CLI 退出码、HTTP 状态码与用户指南的统一来源。
"""

from __future__ import annotations

from dataclasses import dataclass

# ---- 退出码 -------------------------------------------------------------
# CLI 对外承诺的稳定退出码；错误码目录据此给出每个错误码的退出码。
EXIT_OK = 0
EXIT_LOCAL_ERROR = 1
EXIT_CONTRACT_ERROR = 2
EXIT_TIMEOUT = 3
EXIT_INTERRUPTED = 130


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
# F-STATE-003：写入声明的基准版本已过期，条目已被他人更新。
ERR_KB_VERSION_CONFLICT = "kb_version_conflict"
# F-COLLAB-002：按能力找人时没有可用且具备该能力的其他 agent。
ERR_NO_CAPABLE_AGENT = "no_capable_agent"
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

# 设计第 19 节建议的扩展错误码；它们同样对外可见，必须出现在错误码目录里。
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


@dataclass(frozen=True)
class ErrorSpec:
    """一个对外错误码的稳定元数据。

    ``scope`` 为 ``contract`` 表示错误码由 ``PlatoonError`` 抛出；``cli`` 表示
    CLI 进程自身的稳定输出（超时、中断、本地错误）。
    """

    code: str
    category: str
    summary: str
    exit_code: int = EXIT_CONTRACT_ERROR
    http_status: int | None = None
    scope: str = "contract"

    def as_dict(self) -> dict[str, object]:
        """返回稳定的机器可读字段，供 ``platoon errors --json`` 使用。"""
        return {
            "code": self.code,
            "category": self.category,
            "exit_code": self.exit_code,
            "http_status": self.http_status,
            "scope": self.scope,
            "summary": self.summary,
        }


# 分类顺序即 ``platoon errors`` 的稳定输出顺序。
ERROR_CATEGORIES = (
    "spec",
    "model",
    "task",
    "knowledge",
    "tool",
    "recording",
    "channel",
    "member",
    "cli",
)

# 对外错误码目录（F-CLI-010）：新增错误码必须同时更新这里与用户指南 6.6。
ERROR_CATALOG: tuple[ErrorSpec, ...] = (
    ErrorSpec("invalid_org_spec", "spec", "组织声明字段缺失、类型错误或角色引用非法"),
    ErrorSpec("model_unavailable", "model", "非 scripted 模型缺少 provider，或运行期模型调用失败"),
    ErrorSpec("invalid_state", "task", "当前任务状态不允许该操作"),
    ErrorSpec("no_capable_agent", "task", "按能力找不到可用的其他 agent"),
    ErrorSpec("not_direct_subordinate", "task", "委派对象不是直接下级"),
    ErrorSpec("rate_limited", "task", "外部请求超过组织声明的限流阈值", http_status=429),
    ErrorSpec("task_already_ended", "task", "任务已进入终态，不能再操作"),
    ErrorSpec("unknown_agent", "task", "角色未在组织声明中定义", http_status=400),
    ErrorSpec("unknown_task", "task", "任务 ID 不存在", http_status=404),
    ErrorSpec("kb_not_found", "knowledge", "共享知识键不存在"),
    ErrorSpec("kb_not_owner", "knowledge", "非 owner 尝试写入共享知识"),
    ErrorSpec("kb_version_conflict", "knowledge", "写入声明的基准版本已过期，条目已被他人更新"),
    ErrorSpec("file_not_found", "tool", "工具要读取的文件不存在", exit_code=EXIT_LOCAL_ERROR),
    ErrorSpec("outside_workspace", "tool", "工具路径越出工作区"),
    ErrorSpec("tool_not_allowed", "tool", "agent 调用了未授权工具"),
    ErrorSpec("workspace_not_configured", "tool", "未配置工作区就调用文件工具"),
    ErrorSpec("invalid_recording", "recording", "录制结构非法或版本不支持"),
    ErrorSpec("replay_diverged", "recording", "回放结果与录制不一致"),
    ErrorSpec("internal_error", "channel", "服务端内部错误（响应不泄露 traceback）", http_status=500),
    ErrorSpec("invalid_request", "channel", "HTTP 请求格式或字段非法", http_status=400),
    ErrorSpec("method_not_allowed", "channel", "HTTP 路径存在但不支持当前方法", http_status=405),
    ErrorSpec("not_found", "channel", "HTTP 路由不存在", http_status=404),
    ErrorSpec("unauthorized", "channel", "缺少或无效的访问令牌", http_status=401),
    ErrorSpec("invalid_member", "member", "成员名非法或组织缺少 owner", http_status=400),
    ErrorSpec("invalid_membership", "member", "成员状态文件损坏或字段非法", http_status=400),
    ErrorSpec("invalid_role", "member", "成员角色不是 owner/admin/member", http_status=400),
    ErrorSpec("invitation_exists", "member", "该成员已有待接受邀请", http_status=409),
    ErrorSpec("invitation_expired", "member", "邀请已超过有效期", http_status=410),
    ErrorSpec("invitation_not_found", "member", "邀请 token 不存在", http_status=404),
    ErrorSpec("invitation_not_pending", "member", "邀请已被接受、撤销或过期", http_status=409),
    ErrorSpec("last_owner", "member", "操作会导致组织失去最后一个 owner", http_status=409),
    ErrorSpec("member_exists", "member", "成员已存在", http_status=409),
    ErrorSpec("member_not_found", "member", "成员不存在", http_status=404),
    ErrorSpec("permission_denied", "member", "当前成员权限不足", http_status=403),
    ErrorSpec(
        "cli_error", "cli", "CLI 本地/IO/参数错误（非契约错误）", exit_code=EXIT_LOCAL_ERROR, scope="cli"
    ),
    ErrorSpec("interrupted", "cli", "用户中断（Ctrl-C 或 SIGTERM）", exit_code=EXIT_INTERRUPTED, scope="cli"),
    ErrorSpec("timeout", "cli", "等待任务状态超时", exit_code=EXIT_TIMEOUT, scope="cli"),
)

ERROR_SPECS = {spec.code: spec for spec in ERROR_CATALOG}

# 由目录派生，避免新增错误码时漏登记。``cli`` 作用域是 CLI 输出，不是异常码。
CONTRACT_ERROR_CODES = frozenset(spec.code for spec in ERROR_CATALOG if spec.scope == "contract")
CLI_ERROR_CODES = frozenset(spec.code for spec in ERROR_CATALOG if spec.scope == "cli")


def exit_code_for(code: str, default: int = EXIT_CONTRACT_ERROR) -> int:
    """返回错误码对应的 CLI 退出码；未知错误码按契约错误处理。"""
    spec = ERROR_SPECS.get(code)
    return default if spec is None else spec.exit_code


def http_status_for(code: str) -> int | None:
    """返回错误码在 HTTP 渠道使用的状态码；不适用时返回 ``None``。"""
    spec = ERROR_SPECS.get(code)
    return None if spec is None else spec.http_status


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
# 平级协作请求状态（F-COLLAB-001）。
COLLAB_STATUSES = frozenset({"pending", "accepted", "rejected"})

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
        "collab_request",
        "collab_respond",
        "propose_evolution",
        "hang",
        "spend",
        "wait",
    }
)

TOOL_NAMES = frozenset({"read_file", "write_file", "run_tests"})
