"""CLI 共享的退出码、错误提示、渲染与小工具。

从 ``cli.py`` 拆出，供命令实现、交互 shell 与参数解析复用；模块加载阶段
只依赖标准库与错误常量，不拉起 org/LLM/YAML 等重模块。
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import signal
import sys
import time
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .errors import (
    ACTION_NAMES,
    ERR_FILE_NOT_FOUND,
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
    ERR_LAST_OWNER,
    ERR_MEMBER_EXISTS,
    ERR_MEMBER_NOT_FOUND,
    ERR_MODEL_UNAVAILABLE,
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
from .errors import EXIT_CONTRACT_ERROR as EXIT_CONTRACT_ERROR
from .errors import EXIT_INTERRUPTED as EXIT_INTERRUPTED
from .errors import EXIT_LOCAL_ERROR as EXIT_LOCAL_ERROR
from .errors import EXIT_OK as EXIT_OK
from .errors import EXIT_TIMEOUT as EXIT_TIMEOUT

if TYPE_CHECKING:
    from .org import Org

_TERMINAL = {"succeeded", "failed", "cancelled"}

# 退出码常量从错误码目录导入并在这里保持向后兼容的 re-export。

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
    ERR_INVALID_STATE: "在 shell 中执行 `task <id>` 查看当前状态，再选择允许的操作。",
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


class ScriptedFileModel:
    """从 YAML/JSON 脚本文件读取回合；没有脚本的角色保持等待。"""

    def __init__(self, scripts: dict[str, list[dict[str, Any]]]) -> None:
        self._scripts = {role: deque(turns) for role, turns in scripts.items()}

    def next_turn(self, role: str, observation: Any) -> dict[str, Any] | None:
        queue = self._scripts.get(role)
        if not queue:
            return {"action": "wait"}
        return queue.popleft()


def _install_signal_handlers() -> None:
    """把可捕获的终止信号转换成 KeyboardInterrupt，走已有的导出/清理路径。

    POSIX 用 ``SIGTERM``；Windows 没有可捕获的 SIGTERM，改用 ``SIGBREAK``
    （Ctrl+Break）。SIGINT 保持默认，仍然由各命令的 ``KeyboardInterrupt`` 处理。
    """
    name = "SIGBREAK" if os.name == "nt" else "SIGTERM"
    signum = getattr(signal, name, None)
    if signum is None:
        return

    def _interrupt(_signum: int, _frame: Any) -> None:
        raise KeyboardInterrupt

    # 非主线程或受限运行环境里无法安装信号处理器；不影响正常命令。
    with contextlib.suppress(OSError, ValueError):
        signal.signal(signum, _interrupt)


def _export_if_requested(org: Org, args: argparse.Namespace) -> None:
    if args.export is None:
        return
    path = org.export_recording(args.export)
    print(f"recording: {path}", file=sys.stderr)


def _wait_for_state(
    org: Org,
    task_id: str,
    states: set[str],
    timeout: float,
    *,
    announce_approval: bool = False,
) -> bool:
    deadline = time.monotonic() + timeout
    announced = False
    while time.monotonic() < deadline:
        task = org.task(task_id)
        if task["state"] in states:
            return True
        if announce_approval and not announced and "awaiting_human" not in states:
            waiting = org.approvals()
            if waiting:
                first = waiting[0]
                print(
                    f"approval_required: 任务 {first['id']} 正在等待人工审批；"
                    "在交互式 shell 中运行 approvals 查看，"
                    f"再用 takeover {first['id']} continue|deliver|cancel。",
                    file=sys.stderr,
                )
                announced = True
        time.sleep(0.02)
    return org.task(task_id)["state"] in states


def _parse_audit_filters(tokens: list[str]) -> dict[str, Any]:
    mapping = {
        "--action": "action",
        "--actor": "actor_filter",
        "--target": "target",
        "--outcome": "outcome",
        "--since": "since",
        "--limit": "limit",
    }
    filters: dict[str, Any] = {}
    index = 0
    while index < len(tokens):
        option = tokens[index]
        if option not in mapping or index + 1 >= len(tokens):
            raise ValueError(
                "用法：audit [--action A] [--actor M] [--target T] "
                "[--outcome ok|denied|rejected] [--since ISO] [--limit N]"
            )
        value: Any = tokens[index + 1]
        if option == "--limit":
            try:
                value = int(value)
            except ValueError as exc:
                raise ValueError("--limit 必须是正整数") from exc
        filters[mapping[option]] = value
        index += 2
    return filters


def _parse_submit(tokens: list[str]) -> tuple[str, str, str]:
    to: str | None = None
    acceptance = ""
    goal: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token in {"--to", "-t"} and index + 1 < len(tokens):
            to = tokens[index + 1]
            index += 2
            continue
        if token in {"--acceptance", "-a"} and index + 1 < len(tokens):
            acceptance = tokens[index + 1]
            index += 2
            continue
        goal.append(token)
        index += 1
    if to is None:
        raise ValueError("用法：submit --to <role> [--acceptance <text>] <goal>")
    if not goal:
        raise ValueError("submit 需要目标描述")
    return " ".join(goal), acceptance, to


def _load_scripts(path: Path) -> dict[str, list[dict[str, Any]]]:
    import yaml

    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"无法读取脚本文件 {path}：{exc.strerror or exc}") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        problem = getattr(exc, "problem", None) or "YAML 语法错误"
        where = f"第 {mark.line + 1} 行第 {mark.column + 1} 列" if mark is not None else "未知位置"
        raise ValueError(f"脚本 YAML 解析失败（{where}）：{problem}") from exc
    if isinstance(data, dict) and isinstance(data.get("roles"), dict):
        data = data["roles"]
    if not isinstance(data, dict):
        raise ValueError(f"脚本文件必须是角色到回合列表的映射：{path}")
    scripts: dict[str, list[dict[str, Any]]] = {}
    for role, turns in data.items():
        if not isinstance(turns, list):
            raise ValueError(f"角色 {role} 的脚本必须是列表")
        parsed: list[dict[str, Any]] = []
        for turn in turns:
            if not isinstance(turn, dict) or turn.get("action") not in ACTION_NAMES:
                raise ValueError(f"角色 {role} 的回合非法：{turn!r}")
            parsed.append(dict(turn))
        scripts[str(role)] = parsed
    return scripts


def _maybe_json(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return text


def _need(tokens: list[str], usage: str) -> str:
    if not tokens:
        raise ValueError(f"用法：{usage}")
    return tokens[0]


def _emit(value: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(value, ensure_ascii=False, indent=2, default=str))
    elif isinstance(value, (dict, list)):
        import yaml

        print(yaml.safe_dump(value, allow_unicode=True, sort_keys=False).rstrip())
    else:
        print(value)


def _print_error(code: str, reason: str, *, hint: str | None = None) -> None:
    """输出稳定错误码、原因与可执行的修复建议。"""
    print(f"{code}: {reason}", file=sys.stderr)
    advice = hint if hint is not None else _hint_for(code, reason)
    if advice:
        print(f"提示：{advice}", file=sys.stderr)


_HELP = """\
命令分组：
  组织与任务
    agents                     列出 agent
    tree                       汇报树
    tasks                      全部任务
    task <id>                  查询任务
    submit --to <role> [--acceptance <text>] <goal>
                               下发任务
    cancel <id>                取消任务
    takeover <id> <continue|deliver|cancel> [payload]
                               人工接管
    approvals                  等待人工接管的任务
    supervisor                 监督状态
    violations <agent>         违规次数
  查询
    received <agent>           查看 agent 收到的频道消息
    kb <key>                   读取共享知识
    budget [agent]             查询预算
    usage [agent]              查询预算与用量明细
    audit [--action A] [--actor M] [--target T] [--outcome O] [--since ISO] [--limit N]
                               查询审计日志（owner/admin）
  成员与权限
    whoami                     当前成员与角色
    members                    成员列表
    member <name>              成员详情
    invite <name> [role]       邀请成员（owner/admin）
    invitations [status]       邀请列表（owner/admin）
    accept <token>             接受邀请
    revoke <token>             撤销邀请（owner/admin）
    remove <name>              移除成员（owner/admin）
    role <name> <role>         修改成员角色（仅 owner）
    permissions                角色权限矩阵
    su <member>                切换当前成员
  渠道
    publish <channel> <json>   向频道发布
  录制
    export <path>              导出录制
    recording <path>           读取录制摘要
  退出
    stop / quit                停止组织并退出
    help                       显示本帮助

提示：命令写错时会给出修复建议；退出后用 `platoon --help` 查看命令分组与示例。
"""
