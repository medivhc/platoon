"""错误码到可执行修复建议的共享映射。

CLI（``cli_common``）与 HTTP 渠道（``httpapi``）共用同一份提示，避免同一个
错误码在两个入口给出不同的下一步。错误码是稳定契约，提示文案随 UX 迭代调整。
"""

from __future__ import annotations

from .errors import (
    ERR_FILE_NOT_FOUND,
    ERR_INTERNAL_ERROR,
    ERR_INVALID_MEMBER,
    ERR_INVALID_MEMBERSHIP,
    ERR_INVALID_ORG_SPEC,
    ERR_INVALID_RECORDING,
    ERR_INVALID_REQUEST,
    ERR_INVALID_ROLE,
    ERR_INVALID_STATE,
    ERR_INVITATION_EXISTS,
    ERR_INVITATION_EXPIRED,
    ERR_INVITATION_NOT_FOUND,
    ERR_INVITATION_NOT_PENDING,
    ERR_KB_NOT_FOUND,
    ERR_KB_NOT_OWNER,
    ERR_KB_VERSION_CONFLICT,
    ERR_LAST_OWNER,
    ERR_MEMBER_EXISTS,
    ERR_MEMBER_NOT_FOUND,
    ERR_METHOD_NOT_ALLOWED,
    ERR_MODEL_UNAVAILABLE,
    ERR_NO_CAPABLE_AGENT,
    ERR_NOT_DIRECT_SUBORDINATE,
    ERR_NOT_FOUND,
    ERR_OUTSIDE_WORKSPACE,
    ERR_PERMISSION_DENIED,
    ERR_RATE_LIMITED,
    ERR_REPLAY_DIVERGED,
    ERR_TASK_ALREADY_ENDED,
    ERR_TOOL_NOT_ALLOWED,
    ERR_UNAUTHORIZED,
    ERR_UNKNOWN_AGENT,
    ERR_UNKNOWN_TASK,
    ERR_WORKSPACE_NOT_CONFIGURED,
)

# 错误码到修复建议的映射。错误码保持稳定，提示会随 UX 迭代调整。
_ERROR_HINTS: dict[str, str] = {
    ERR_INVALID_ORG_SPEC: "检查组织声明的必填字段与角色引用，可先运行 `platoon validate <spec>` 预检。",
    ERR_MODEL_UNAVAILABLE: "把该角色的 model 改为 scripted，或配置模型 provider 与凭据后重试。",
    ERR_INVALID_RECORDING: "确认录制由当前版本导出且未被修改；可用 `platoon run --export <path>` 重新生成。",
    ERR_REPLAY_DIVERGED: "用导出时的同一版本与配置回放；若改过组织声明或脚本，请重新导出录制。",
    ERR_FILE_NOT_FOUND: "检查路径是否存在，或先用 `platoon run ... --export <path>` 生成文件。",
    ERR_UNKNOWN_AGENT: "运行 `platoon validate <spec>`，或在交互 shell 里用 `agents` 查看可用角色。",
    ERR_UNKNOWN_TASK: "在交互 shell 里运行 `tasks` 查看任务 ID，或确认录制中的任务是否已结束。",
    ERR_KB_NOT_FOUND: "先确认组织声明里的 knowledge 键名，再在 shell 中执行 `kb <key>`。",
    ERR_KB_VERSION_CONFLICT: (
        "共享知识已被他人更新；重新读取 `kb <key>` 拿到最新 version，再带上新的 base_version 重试写入。"
    ),
    ERR_INVALID_STATE: "在 shell 中执行 `task <id>` 查看当前状态，再选择允许的操作。",
    ERR_NO_CAPABLE_AGENT: (
        "检查组织声明中是否有其他角色声明了该 capabilities 标签，并确认其未处于暂停、失联状态。"
    ),
    ERR_TASK_ALREADY_ENDED: "终态任务不能再操作；如需继续，请重新提交任务。",
    ERR_TOOL_NOT_ALLOWED: "把该工具加入组织声明的 tools 白名单，然后重启组织。",
    ERR_NOT_DIRECT_SUBORDINATE: "只能委派给自己的直接下级；检查组织声明里的 reports_to 层级。",
    ERR_KB_NOT_OWNER: "共享知识只有 owner 可写；请 owner 更新，或换用 owner 身份。",
    ERR_OUTSIDE_WORKSPACE: "工具路径必须位于 workspace.repo 内；改用相对路径并避免 `..` 越界。",
    ERR_RATE_LIMITED: "请求超过 rate_limit；降低频率，或调大 max_requests / window_s 后重启组织。",
    ERR_WORKSPACE_NOT_CONFIGURED: "先在组织声明中配置 workspace.repo 与 workspace.test，再使用工具动作。",
    ERR_PERMISSION_DENIED: "当前成员权限不足；换用 owner/admin，或运行 `platoon permissions` 查看矩阵。",
    ERR_MEMBER_NOT_FOUND: "用 `platoon members <spec>` 查看现有成员名。",
    ERR_MEMBER_EXISTS: "该成员已存在；用 `platoon role` 调整角色，或先 `platoon remove` 再邀请。",
    ERR_INVALID_MEMBER: (
        "成员名需非空、不含空白且不与角色重名，并至少保留一个 owner；用 `platoon members` 复核。"
    ),
    ERR_INVALID_ROLE: "成员角色只能是 owner/admin/member；运行 `platoon permissions` 查看矩阵。",
    ERR_LAST_OWNER: "组织至少保留一名 owner；先把其他成员提升为 owner，再移除或降级当前 owner。",
    ERR_INVITATION_NOT_FOUND: "用 `platoon invitations <spec>` 查看有效邀请 token。",
    ERR_INVITATION_EXISTS: (
        "该成员已有待接受邀请；用 `platoon invitations --status pending` 查看，或先 `platoon revoke`。"
    ),
    ERR_INVITATION_NOT_PENDING: "邀请已被接受/撤销/过期；需要时重新执行 `platoon invite`。",
    ERR_INVITATION_EXPIRED: "邀请已过期；重新执行 `platoon invite` 生成新的 token。",
    ERR_INVALID_MEMBERSHIP: (
        "成员状态文件损坏；检查 `record_dir/members.json` 的 JSON 与字段，必要时从组织声明重建。"
    ),
    ERR_INVALID_REQUEST: "检查请求字段与类型；`platoon serve --help` 与用户指南 8.2 有请求格式示例。",
    ERR_UNAUTHORIZED: "serve 已启用令牌鉴权；在请求头带上 `Authorization: Bearer <token>`。",
    ERR_NOT_FOUND: "检查请求路径；`GET /health` 可用于确认服务在运行。",
    ERR_METHOD_NOT_ALLOWED: "该路径存在但不支持当前 HTTP 方法；按响应 `Allow` 头改用 GET 或 POST。",
    ERR_INTERNAL_ERROR: "服务端处理请求时发生内部错误；查看服务日志定位，必要时重试或报告问题。",
}


def _hint_for(code: str, reason: str) -> str | None:
    """返回可执行的修复建议；没有合适建议时返回 ``None``。"""
    hint = _ERROR_HINTS.get(code)
    if code == ERR_INVALID_ORG_SPEC and ("无法读取" in reason or "No such file" in reason):
        return "检查组织声明路径是否存在，以及 YAML 缩进与必填字段；可先运行 `platoon validate <spec>` 预检。"
    if hint is not None:
        return hint
    if code == "timeout":
        return "增大 `--wait`，或用 `--wait-state` 选择更早的状态；已请求的录制仍会导出。"
    if code == "interrupted":
        return "已安全停止；需要继续时重新运行命令即可。"
    if code != "cli_error":
        return None
    if "未知命令" in reason:
        return "在交互 shell 里运行 `help` 查看分组命令，或退出后用 `platoon --help`。"
    if "脚本 YAML 解析失败" in reason:
        return "检查 YAML 缩进、冒号与括号；脚本格式见 `platoon run --help` 的示例。"
    if "Is a directory" in reason or "是一个目录" in reason:
        return (
            "路径指向目录；请提供具体文件路径，例如 `--script turns.yaml`、"
            "`--export run.json`，或 `platoon replay recordings/run.json`。"
        )
    if "Not a directory" in reason or "不是目录" in reason:
        return "路径中的某一级不是目录；检查 `--record-dir` / `--script` / `--export` 的上级路径。"
    if "无法读取脚本文件" in reason:
        return "检查 `--script` 路径是否存在、是否可读。"
    if "脚本" in reason:
        return "脚本格式是“角色名 → 回合列表”的 YAML/JSON，例如 `pm: [{action: wait}]`。"
    if "Address already in use" in reason or "地址已被占用" in reason:
        return "端口已被占用；换一个 `--port`，或用 `--port 0` 让系统分配空闲端口。"
    if any(
        marker in reason
        for marker in (
            "Name or service not known",
            "nodename nor servname",
            "getaddrinfo",
        )
    ):
        return "检查 `--host` 是否可解析；本机调试建议使用默认的 127.0.0.1。"
    if "Permission denied" in reason:
        return "检查文件/目录权限；若监听 1024 以下端口，改用 1024 以上端口或提升权限。"
    if "File exists" in reason:
        return "目标路径已存在且不是目录；换一个 `--record-dir`，或先移走同名文件。"
    if "无法启动 HTTP 服务" in reason:
        return "检查 `--host` 是否可解析、`--port` 是否被占用；可用 `--port 0` 让系统分配空闲端口。"
    if "用法" in reason or "需要" in reason:
        return "运行 `platoon --help` 或对应子命令的 `--help` 查看参数格式与示例。"
    if "No such file" in reason or "文件不存在" in reason:
        return "检查路径是否存在；回放/对比需要录制文件，可先用 `platoon run --export <path>` 生成。"
    if "文件" in reason or "路径" in reason:
        return "检查路径是否正确，或先用 `platoon run ... --export <path>` 生成录制。"
    return "运行 `platoon --help` 查看命令分组与示例。"
