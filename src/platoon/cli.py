"""Platoon 命令行入口：启动组织、下发任务、查询状态。"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import signal
import sys
import time
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING, Any, NoReturn

from . import __version__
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
    TASK_STATES,
    PlatoonError,
)
from .platforms import split_command_line

if TYPE_CHECKING:
    from .org import Org

# 启动路径优化：``platoon --version`` / ``--help`` / ``validate`` 不应为一个版本号
# 拉起整套 org、agent、LLM 与 YAML 实现。重模块（api/org/spec/yaml）改为在真正执行
# 命令时再导入，模块加载阶段只保留 argparse 与错误常量。

_TERMINAL = {"succeeded", "failed", "cancelled"}

# 对外承诺的稳定退出码（F-CLI-009）。新增命令也必须复用这些常量，不要直接写数字。
EXIT_OK = 0
EXIT_LOCAL_ERROR = 1
EXIT_CONTRACT_ERROR = 2
EXIT_TIMEOUT = 3
EXIT_INTERRUPTED = 130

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


class _ArgumentParser(argparse.ArgumentParser):
    """参数错误时统一退出码并给出帮助入口。"""

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(
            EXIT_CONTRACT_ERROR,
            f"{self.prog}: 参数错误：{message}\n提示：运行 `{self.prog} --help` 查看用法与示例。\n",
        )


def _finite_float(text: str) -> float:
    """把命令行文本转成有限浮点数；``nan`` / ``inf`` 直接作为参数错误。"""
    try:
        value = float(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"必须是数字：{text!r}") from exc
    if not math.isfinite(value):
        raise argparse.ArgumentTypeError("必须是有限数字，不能是 nan / inf")
    return value


def _non_negative_seconds(text: str) -> float:
    value = _finite_float(text)
    if value < 0:
        raise argparse.ArgumentTypeError("必须是非负秒数，例如 5 或 0.5")
    return value


def _positive_seconds(text: str) -> float:
    value = _finite_float(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("必须是大于 0 的秒数，例如 3600")
    return value


def _ttl_seconds(text: str) -> float:
    """邀请有效期：有限正数，且换算成时间戳后仍可被 ``datetime`` 表示。"""
    value = _positive_seconds(text)
    from datetime import datetime

    try:
        datetime.fromtimestamp(time.time() + value)
    except (OverflowError, OSError, ValueError) as exc:
        raise argparse.ArgumentTypeError(
            "邀请有效期过长，超出可表示范围；请使用合理的秒数，例如 3600（1 小时）或 86400（1 天）"
        ) from exc
    return value


def _iso_time(text: str) -> str:
    """校验 ISO 8601 时间（允许 ``Z`` 结尾），返回原始文本交给成员模块解析。"""
    from datetime import datetime

    normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "必须是 ISO 8601 时间，例如 2026-12-13T00:00:00Z 或 2026-12-13T08:00:00+08:00"
        ) from exc
    return text


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"必须是整数：{text!r}") from exc
    if value <= 0:
        raise argparse.ArgumentTypeError("必须是正整数")
    return value


def _non_negative_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"必须是非负整数：{text!r}") from exc
    if value < 0:
        raise argparse.ArgumentTypeError("必须是非负整数")
    return value


def _port_number(text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"端口必须是整数：{text!r}") from exc
    if not 0 <= value <= 65535:
        raise argparse.ArgumentTypeError("端口必须在 0-65535 之间（0 表示自动分配）")
    return value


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


def main(argv: list[str] | None = None) -> int:
    _install_signal_handlers()
    parser, subparsers = _build_parser()
    args, extras = parser.parse_known_args(argv)
    if extras:
        # argparse 默认把子命令后的多余参数交回顶层 parser，导致提示指向
        # `platoon --help` 而不是用户刚输入的子命令。这里显式转交给子命令，
        # 保持“参数错误指向对应子命令”的契约。
        message = f"unrecognized arguments: {' '.join(extras)}"
        command_parser = subparsers.choices.get(getattr(args, "command", None) or "")
        if command_parser is not None:
            command_parser.error(message)
        parser.error(message)
    if args.command is None:
        parser.print_help()
        return EXIT_OK
    try:
        if args.command == "validate":
            return _cmd_validate(args)
        if args.command == "run":
            return _cmd_run(args)
        if args.command == "replay":
            return _cmd_replay(args)
        if args.command == "compare":
            return _cmd_compare(args)
        if args.command == "serve":
            return _cmd_serve(args)
        if args.command == "members":
            return _cmd_members(args)
        if args.command == "invitations":
            return _cmd_invitations(args)
        if args.command == "invite":
            return _cmd_invite(args)
        if args.command == "accept":
            return _cmd_accept(args)
        if args.command == "revoke":
            return _cmd_revoke(args)
        if args.command == "remove":
            return _cmd_remove(args)
        if args.command == "role":
            return _cmd_role(args)
        if args.command == "audit":
            return _cmd_audit(args)
        if args.command == "permissions":
            return _cmd_permissions(args)
    except PlatoonError as exc:
        _print_error(exc.code, exc.reason or str(exc))
        return EXIT_CONTRACT_ERROR
    except KeyboardInterrupt:
        _print_error("interrupted", "已中断")
        return EXIT_INTERRUPTED
    except (OSError, ValueError) as exc:
        _print_error("cli_error", str(exc))
        return EXIT_LOCAL_ERROR
    finally:
        from .tracing import shutdown

        shutdown()
    return EXIT_LOCAL_ERROR


_MAIN_EPILOG = """\
命令分组：
  组织与任务
    validate   校验组织声明
    run        启动组织，可选下发任务并等待
  录制与回放
    replay     确定性回放一份录制
    compare    用同一份录制对比配置变更的影响
  渠道
    serve      启动 HTTP / webhook 渠道

示例：
  platoon validate examples/demo/org.yaml
  platoon run examples/demo/org.yaml --script examples/demo/turns.yaml --wait 10
  platoon replay examples/demo/run.json --json
  platoon compare examples/demo/run.json --org examples/demo/org.yaml
  platoon serve examples/demo/org.yaml --script examples/demo/turns.yaml --port 8080

退出码：
  0   成功
  1   本地/IO 错误（例如录制/脚本文件不存在、脚本格式错误）
  2   契约/参数错误（例如非法声明或声明文件不可读、非法录制、参数缺失）
  3   等待超时
  130 人工中断

每个子命令都有独立示例，例如 `platoon run --help`。
"""


def _add_command(
    sub: Any,
    name: str,
    summary: str,
    examples: list[str],
) -> argparse.ArgumentParser:
    """新增一个带示例的子命令；示例统一放在 ``--help`` 末尾。"""
    epilog = "示例：\n" + "\n".join(f"  {line}" for line in examples)
    return sub.add_parser(
        name,
        help=summary,
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )


def _add_membership_args(parser: argparse.ArgumentParser, *, json_flag: bool = True) -> None:
    parser.add_argument("spec", type=Path, help="组织声明")
    parser.add_argument("--record-dir", type=Path, default=Path("recordings"))
    parser.add_argument("--as", dest="actor", metavar="MEMBER", help="以哪个成员身份执行")
    if json_flag:
        parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")


def _build_parser() -> tuple[argparse.ArgumentParser, argparse._SubParsersAction]:
    parser = _ArgumentParser(
        prog="platoon",
        description="像公司一样组织 agent。\n\n运行 `platoon <命令> --help` 查看子命令参数与示例。",
        epilog=_MAIN_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"platoon {__version__}")
    sub = parser.add_subparsers(dest="command", title="命令", metavar="<命令>")

    validate = _add_command(
        sub,
        "validate",
        "校验组织声明",
        [
            "platoon validate examples/demo/org.yaml",
            "platoon validate examples/tutorial/hello-org.yaml --json",
        ],
    )
    validate.add_argument("spec", type=Path, help="组织声明 YAML 路径")
    validate.add_argument("--json", action="store_true", help="以 JSON 输出结果")

    run = _add_command(
        sub,
        "run",
        "启动一个组织",
        [
            (
                "platoon run examples/demo/org.yaml --script examples/demo/turns.yaml "
                '--submit "交付登录功能" --acceptance "可以登录" --to pm --wait 10'
            ),
            (
                "platoon run examples/tutorial/hello-org.yaml "
                "--script examples/tutorial/hello-turns.yaml "
                "--record-dir recordings --export run.json"
            ),
        ],
    )
    run.add_argument("spec", type=Path, help="组织声明 YAML 路径")
    run.add_argument("--script", type=Path, help="scripted 回合脚本（YAML/JSON）")
    run.add_argument(
        "--record-dir",
        type=Path,
        default=Path("recordings"),
        help="录制输出目录，默认 recordings",
    )
    run.add_argument("--submit", metavar="GOAL", help="启动后立即下发一个目标")
    run.add_argument("--acceptance", default="", help="目标的验收标准")
    run.add_argument("--to", metavar="ROLE", help="目标交给哪个角色；使用 --submit 时必填")
    run.add_argument(
        "--wait",
        type=_non_negative_seconds,
        default=None,
        metavar="SECONDS",
        help="等待任务的秒数；必须是有限非负数",
    )
    run.add_argument(
        "--wait-state",
        dest="wait_states",
        action="append",
        choices=sorted(TASK_STATES),
        help="等待任务进入的状态，可重复",
    )
    run.add_argument("--export", type=Path, help="退出前导出录制")
    run.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    run.add_argument("--as", dest="actor", metavar="MEMBER", help="以哪个成员身份进入 shell")

    replay = _add_command(
        sub,
        "replay",
        "确定性回放一份录制",
        [
            "platoon replay examples/demo/run.json --json",
            "platoon replay examples/demo/run.json --task t1",
        ],
    )
    replay.add_argument("recording", type=Path, help="要回放的录制文件")
    replay.add_argument(
        "--task",
        dest="task_ids",
        action="append",
        metavar="ID",
        help="只输出指定任务，可重复",
    )
    replay.add_argument("--json", action="store_true", help="以 JSON 输出结果")

    compare = _add_command(
        sub,
        "compare",
        "用同一份录制对比配置变更的影响",
        [
            "platoon compare examples/demo/run.json --json",
            "platoon compare examples/demo/run.json --org examples/demo/org.yaml --json",
        ],
    )
    compare.add_argument("recording", type=Path, help="基线录制文件")
    compare.add_argument("--org", dest="spec", type=Path, help="候选组织声明；默认用录制中的声明")
    compare.add_argument("--script", type=Path, help="候选 scripted 回合脚本；默认沿用录制回合")
    compare.add_argument("--json", action="store_true", help="以 JSON 输出结果")

    serve = _add_command(
        sub,
        "serve",
        "启动 HTTP / webhook 渠道",
        [
            "platoon serve examples/demo/org.yaml --script examples/demo/turns.yaml --port 8080",
            "platoon serve examples/demo/team-org.yaml --token secret --port 0 --json",
        ],
    )
    serve.add_argument("spec", type=Path, help="组织声明 YAML 路径")
    serve.add_argument("--script", type=Path, help="scripted 回合脚本（YAML/JSON）")
    serve.add_argument(
        "--record-dir",
        type=Path,
        default=Path("recordings"),
        help="录制输出目录，默认 recordings",
    )
    serve.add_argument("--host", default="127.0.0.1", help="监听地址，默认 127.0.0.1")
    serve.add_argument(
        "--port",
        type=_port_number,
        default=8080,
        help="监听端口（0-65535）；0 表示由系统分配",
    )
    serve.add_argument(
        "--token",
        default=os.environ.get("PLATOON_API_TOKEN"),
        help="共享访问令牌；默认读取 PLATOON_API_TOKEN，未设置则不鉴权",
    )
    serve.add_argument("--export", type=Path, help="退出前导出录制")
    serve.add_argument("--json", action="store_true", help="启动信息以 JSON 输出")

    members = _add_command(
        sub,
        "members",
        "列出组织成员（支持筛选与分页）",
        [
            "platoon members examples/demo/team-org.yaml --record-dir recordings",
            "platoon members examples/demo/team-org.yaml --role admin --limit 20 --offset 0 --json",
            "platoon members examples/demo/team-org.yaml --query ali --as alice --json",
        ],
    )
    _add_membership_args(members)
    members.add_argument("--role", choices=["owner", "admin", "member"], help="只显示指定角色")
    members.add_argument("--query", metavar="TEXT", help="按成员名或显示名模糊筛选")
    members.add_argument("--limit", type=_positive_int, help="每页数量；必须是正整数")
    members.add_argument("--offset", type=_non_negative_int, help="从第 N 个成员开始；必须是非负整数")

    invitations = _add_command(
        sub,
        "invitations",
        "列出成员邀请",
        [
            "platoon invitations examples/demo/team-org.yaml --status pending",
            "platoon invitations examples/demo/team-org.yaml --json",
        ],
    )
    _add_membership_args(invitations)
    invitations.add_argument("--status", choices=["pending", "accepted", "revoked", "expired"])

    invite = _add_command(
        sub,
        "invite",
        "邀请一名成员",
        [
            "platoon invite examples/demo/team-org.yaml dave --role member --as alice",
            "platoon invite examples/demo/team-org.yaml dave --ttl 3600 --record-dir recordings --json",
        ],
    )
    _add_membership_args(invite)
    invite.add_argument("name", help="被邀请成员名")
    invite.add_argument("--role", default="member", choices=["owner", "admin", "member"])
    invite.add_argument(
        "--ttl",
        type=_ttl_seconds,
        default=None,
        metavar="SECONDS",
        help="邀请有效期秒数；必须是有限正数且不超过可表示范围",
    )

    accept = _add_command(
        sub,
        "accept",
        "接受成员邀请",
        ["platoon accept examples/demo/team-org.yaml inv_xxx --record-dir recordings"],
    )
    _add_membership_args(accept)
    accept.add_argument("token", help="邀请 token")

    revoke = _add_command(
        sub,
        "revoke",
        "撤销成员邀请",
        ["platoon revoke examples/demo/team-org.yaml inv_xxx --as alice"],
    )
    _add_membership_args(revoke)
    revoke.add_argument("token", help="邀请 token")

    remove = _add_command(
        sub,
        "remove",
        "移除成员",
        ["platoon remove examples/demo/team-org.yaml dave --as alice"],
    )
    _add_membership_args(remove)
    remove.add_argument("name", help="成员名")

    role = _add_command(
        sub,
        "role",
        "修改成员角色（仅 owner）",
        ["platoon role examples/demo/team-org.yaml dave admin --as alice"],
    )
    _add_membership_args(role)
    role.add_argument("name", help="成员名")
    role.add_argument("role", choices=["owner", "admin", "member"])

    audit = _add_command(
        sub,
        "audit",
        "查询审计日志（仅 owner/admin）",
        [
            "platoon audit examples/demo/team-org.yaml --as alice --limit 20",
            "platoon audit examples/demo/team-org.yaml --action member.role --outcome ok",
        ],
    )
    _add_membership_args(audit)
    audit.add_argument("--action", dest="action_filter", help="按动作过滤")
    audit.add_argument("--actor", dest="actor_filter", help="按操作成员过滤")
    audit.add_argument("--target", help="按目标过滤")
    audit.add_argument("--outcome", choices=["ok", "denied", "rejected"], help="按结果过滤")
    audit.add_argument("--since", type=_iso_time, help="只显示该 ISO 8601 时间之后的条目")
    audit.add_argument("--limit", type=_positive_int, help="最多返回最近 N 条；必须是正整数")

    permissions = _add_command(
        sub,
        "permissions",
        "显示角色权限矩阵",
        ["platoon permissions examples/demo/team-org.yaml --json"],
    )
    _add_membership_args(permissions)

    return parser, sub


def _cmd_validate(args: argparse.Namespace) -> int:
    from .spec import load_spec

    spec = load_spec(args.spec)
    summary = {
        "org": spec.name,
        "roles": list(spec.roles),
        "members": list(spec.members),
        "knowledge": list(spec.knowledge),
        "workspace": str(spec.workspace.repo) if spec.workspace is not None else None,
    }
    _emit(summary, as_json=args.json)
    return EXIT_OK


def _cmd_run(args: argparse.Namespace) -> int:
    from .api import launch

    # 参数错误在启动组织之前失败：否则会先创建 record_dir / worktree 再退出。
    if args.submit and not args.to:
        _print_error("cli_error", "--submit 需要同时提供 --to")
        return EXIT_CONTRACT_ERROR

    scripts = _load_scripts(args.script) if args.script is not None else {}
    model = ScriptedFileModel(scripts)
    args.record_dir.mkdir(parents=True, exist_ok=True)
    org = launch(args.spec, model=model, llm=None, record_dir=args.record_dir)
    try:
        if args.submit:
            task_id = org.submit(args.submit, args.acceptance, args.to, actor=args.actor)
            wait_seconds = 5.0 if args.wait is None else args.wait
            states = set(args.wait_states or _TERMINAL)
            if wait_seconds > 0 and not _wait_for_state(
                org, task_id, states, wait_seconds, announce_approval=True
            ):
                _export_if_requested(org, args)
                _emit(org.task(task_id), args.json)
                _print_error("timeout", f"任务 {task_id} 未在 {wait_seconds}s 内进入 {sorted(states)}")
                return EXIT_TIMEOUT
            _export_if_requested(org, args)
            _emit(org.task(task_id), args.json)
            return EXIT_OK

        if not sys.stdin.isatty():
            code = _repl(org, as_json=args.json, actor=args.actor)
        else:
            _print_banner(org)
            code = _repl(org, as_json=args.json, actor=args.actor)
        _export_if_requested(org, args)
        return code
    except KeyboardInterrupt:
        _export_if_requested(org, args)
        _print_error("interrupted", "已中断，组织已停止")
        return EXIT_INTERRUPTED
    finally:
        org.stop()


def _cmd_serve(args: argparse.Namespace) -> int:
    from .api import launch
    from .httpapi import create_server

    scripts = _load_scripts(args.script) if args.script is not None else {}
    model = ScriptedFileModel(scripts)
    args.record_dir.mkdir(parents=True, exist_ok=True)
    org = launch(args.spec, model=model, llm=None, record_dir=args.record_dir)
    try:
        server = create_server(org, host=args.host, port=args.port, token=args.token)
    except Exception as exc:
        # 绑定失败（含解析器/平台抛出的非 OSError 异常）时组织已经启动，
        # 必须在这里收尾，避免后台线程泄漏；异常详情转成一行可操作提示。
        org.stop()
        _print_error("cli_error", f"无法启动 HTTP 服务：{exc}")
        return EXIT_LOCAL_ERROR
    info = {"event": "listening", "url": server.url, "org": org.spec.name}
    if args.json:
        print(json.dumps(info, ensure_ascii=False))
    else:
        print(f"listening on {server.url}（组织：{org.spec.name}）", file=sys.stderr)
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
        try:
            _export_if_requested(org, args)
        finally:
            org.stop()
    return EXIT_OK


def _membership_registry(spec_path: Path, record_dir: Path):
    from .membership import MemberRegistry
    from .spec import load_spec

    spec = load_spec(spec_path)
    seed = {
        name: {"role": member.role, "display_name": member.display_name}
        for name, member in spec.members.items()
    }
    return spec, MemberRegistry(seed, store=Path(record_dir) / "members.json")


def _cmd_members(args: argparse.Namespace) -> int:
    _, registry = _membership_registry(args.spec, args.record_dir)
    if any(value is not None for value in (args.role, args.query, args.limit, args.offset)):
        page = registry.members_page(
            actor=args.actor,
            role=args.role,
            query=args.query,
            limit=args.limit,
            offset=args.offset or 0,
        )
        _emit(page, args.json)
    else:
        _emit(registry.members(actor=args.actor), args.json)
    return 0


def _cmd_invitations(args: argparse.Namespace) -> int:
    _, registry = _membership_registry(args.spec, args.record_dir)
    _emit(registry.list_invitations(actor=args.actor, status=args.status), args.json)
    return 0


def _cmd_invite(args: argparse.Namespace) -> int:
    _, registry = _membership_registry(args.spec, args.record_dir)
    invitation = registry.invite(
        args.name,
        args.role,
        actor=args.actor,
        ttl_seconds=args.ttl,
    )
    _emit(invitation, args.json)
    return 0


def _cmd_accept(args: argparse.Namespace) -> int:
    _, registry = _membership_registry(args.spec, args.record_dir)
    _emit(registry.accept_invitation(args.token, actor=args.actor), args.json)
    return 0


def _cmd_revoke(args: argparse.Namespace) -> int:
    _, registry = _membership_registry(args.spec, args.record_dir)
    _emit(registry.revoke_invitation(args.token, actor=args.actor), args.json)
    return 0


def _cmd_remove(args: argparse.Namespace) -> int:
    _, registry = _membership_registry(args.spec, args.record_dir)
    _emit(registry.remove(args.name, actor=args.actor), args.json)
    return 0


def _cmd_role(args: argparse.Namespace) -> int:
    _, registry = _membership_registry(args.spec, args.record_dir)
    _emit(registry.set_role(args.name, args.role, actor=args.actor), args.json)
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    _, registry = _membership_registry(args.spec, args.record_dir)
    entries = registry.audit_log(
        actor=args.actor,
        action=args.action_filter,
        actor_filter=args.actor_filter,
        target=args.target,
        outcome=args.outcome,
        since=args.since,
        limit=args.limit,
    )
    _emit(entries, args.json)
    return 0


def _cmd_permissions(args: argparse.Namespace) -> int:
    _, registry = _membership_registry(args.spec, args.record_dir)
    _emit(registry.permission_matrix(actor=args.actor), args.json)
    return 0


class _ReplayGuard:
    """回放不应触碰真实模型；一旦被调用就说明回放路径出了问题。"""

    def next_turn(self, role: str, observation: Any) -> Any:
        raise AssertionError(f"回放不应调用模型：{role}")


def _cmd_replay(args: argparse.Namespace) -> int:
    from .api import load_recording
    from .api import replay as replay_recording

    try:
        recorded = load_recording(args.recording)
    except OSError as exc:
        _print_error(
            "cli_error",
            str(exc),
            hint=(
                "路径指向目录或文件不可读；回放需要录制文件，例如 "
                "`platoon replay recordings/run.json`，或先用 `platoon run --export <path>` 生成。"
            ),
        )
        return EXIT_LOCAL_ERROR
    org: Org | None = None
    try:
        org = replay_recording(args.recording, model=_ReplayGuard())
        tasks = org.tasks_snapshot()
        selected = {task_id: org.task(task_id) for task_id in args.task_ids} if args.task_ids else tasks
        _emit(
            {
                "recording": str(args.recording),
                "org": org.spec.name,
                "verified": True,
                "model_calls": len(recorded["model_calls"]),
                "message_count": len(recorded["messages"]),
                "task_event_count": len(recorded["task_events"]),
                "human_action_count": len(recorded["human_actions"]),
                "tasks": selected,
            },
            args.json,
        )
        return EXIT_OK
    finally:
        if org is not None:
            org.stop()


def _cmd_compare(args: argparse.Namespace) -> int:
    from .api import compare

    model = ScriptedFileModel(_load_scripts(args.script)) if args.script is not None else None
    try:
        result = {
            "recording": str(args.recording),
            **compare(args.recording, spec=args.spec, model=model),
        }
    except OSError as exc:
        _print_error(
            "cli_error",
            str(exc),
            hint=(
                "路径指向目录或文件不可读；对比需要录制文件，例如 "
                "`platoon compare recordings/run.json`，或先用 `platoon run --export <path>` 生成。"
            ),
        )
        return EXIT_LOCAL_ERROR
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        _print_comparison(result)
    return EXIT_OK


def _print_comparison(result: dict[str, Any]) -> None:
    print(f"组织：{result['org']}")
    if not result["changed"]:
        print("对比结果：无差异")
        return
    print(f"对比结果：有差异（{len(result['differences'])} 项）")
    for item in result["differences"]:
        kind = item["kind"]
        if kind == "task":
            print(f"任务 {item['task']}.{item['field']}：{item['baseline']!r} -> {item['candidate']!r}")
        elif kind == "budget":
            print(f"预算 {item['agent']}.{item['field']}：{item['baseline']!r} -> {item['candidate']!r}")
        else:
            print(f"模型调用 {item['role']}：{item['baseline']!r} -> {item['candidate']!r}")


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


def _print_banner(org: Org) -> None:
    print(f"组织已启动：{org.spec.name}")
    print("输入 help 查看命令，quit 退出。")


class _ShellState:
    """交互式 shell 的当前成员；``su`` 只改变这个状态，不影响组织。"""

    def __init__(self, actor: str) -> None:
        self.actor = actor


def _default_actor(org: Org) -> str:
    """返回默认成员；兼容没有 ``membership`` 的旧 stub/合并分支。"""

    membership = getattr(org, "membership", None)
    return getattr(membership, "default_actor", None) or "human"


def _repl(org: Org, *, as_json: bool, actor: str | None = None) -> int:
    state = _ShellState(actor or _default_actor(org))
    while True:
        if sys.stdin.isatty():
            try:
                line = input(f"{state.actor}> ")
            except EOFError:
                return EXIT_OK
        else:
            line = sys.stdin.readline()
            if not line:
                return EXIT_OK
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if not _dispatch(org, line, as_json=as_json, state=state):
            return EXIT_OK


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


def _dispatch(
    org: Org,
    line: str,
    *,
    as_json: bool,
    actor: str | None = None,
    state: _ShellState | None = None,
) -> bool:
    if state is None:
        state = _ShellState(actor or _default_actor(org))
    current = state.actor
    try:
        tokens = split_command_line(line)
    except ValueError as exc:
        _print_error("cli_error", str(exc))
        return True
    if not tokens:
        return True
    command, rest = tokens[0], tokens[1:]
    try:
        if command in {"quit", "exit"}:
            return False
        if command == "stop":
            org.stop()
            return False
        if command == "help":
            print(_HELP)
            return True
        if command == "approvals":
            _emit(org.approvals(), as_json)
        elif command == "su":
            target = _need(rest, "su <member>")
            org.member(target, actor=current)
            state.actor = target
            return True
        elif command == "whoami":
            _emit(org.whoami(actor=current), as_json)
        elif command == "members":
            _emit(org.members(actor=current), as_json)
        elif command == "member":
            _emit(org.member(_need(rest, "member <name>"), actor=current), as_json)
        elif command == "invitations":
            status = rest[0] if rest else None
            _emit(org.invitations(actor=current, status=status), as_json)
        elif command == "invite":
            name = _need(rest, "invite <name> [owner|admin|member]")
            role = rest[1] if len(rest) > 1 else "member"
            _emit(org.invite_member(name, role, actor=current), as_json)
        elif command == "accept":
            _emit(org.accept_invitation(_need(rest, "accept <token>")), as_json)
        elif command == "revoke":
            _emit(org.revoke_invitation(_need(rest, "revoke <token>"), actor=current), as_json)
        elif command == "remove":
            _emit(org.remove_member(_need(rest, "remove <name>"), actor=current), as_json)
        elif command == "role":
            if len(rest) < 2:
                raise ValueError("用法：role <name> <owner|admin|member>")
            _emit(org.set_member_role(rest[0], rest[1], actor=current), as_json)
        elif command == "permissions":
            _emit(org.permission_matrix(actor=current), as_json)
        elif command == "audit":
            _emit(org.audit_log(actor=current, **_parse_audit_filters(rest)), as_json)
        elif command == "agents":
            _emit(org.agents(), as_json)
        elif command == "tree":
            _emit(org.tree(), as_json)
        elif command == "tasks":
            _emit(org.tasks_snapshot(), as_json)
        elif command == "task":
            _emit(org.task(_need(rest, "task <id>")), as_json)
        elif command == "submit":
            goal, acceptance, to = _parse_submit(rest)
            task_id = org.submit(goal, acceptance, to, actor=current)
            _emit({"task": task_id, **org.task(task_id)}, as_json)
        elif command == "cancel":
            org.cancel(_need(rest, "cancel <id>"), actor=current)
            _emit({"cancelled": rest[0]}, as_json)
        elif command == "takeover":
            if len(rest) < 2:
                raise ValueError("用法：takeover <id> <continue|deliver|cancel> [payload]")
            payload: Any = None
            if len(rest) > 2:
                payload = _maybe_json(" ".join(rest[2:]))
            org.takeover(rest[0], rest[1], payload, actor=current)
            _emit(org.task(rest[0]), as_json)
        elif command == "publish":
            if len(rest) < 2:
                raise ValueError("用法：publish <channel> <json-or-text>")
            org.publish(rest[0], _maybe_json(" ".join(rest[1:])), actor=current)
            _emit({"published": rest[0]}, as_json)
        elif command == "received":
            _emit(org.received(_need(rest, "received <agent>")), as_json)
        elif command == "kb":
            _emit(org.kb_get(_need(rest, "kb <key>")), as_json)
        elif command == "budget":
            _emit(org.budget(rest[0] if rest else None), as_json)
        elif command == "usage":
            _emit(org.usage(rest[0] if rest else None), as_json)
        elif command == "supervisor":
            _emit(org.supervisor(), as_json)
        elif command == "violations":
            agent = _need(rest, "violations <agent>")
            _emit({"agent": agent, "violations": org.violations(agent)}, as_json)
        elif command == "export":
            path = org.export_recording(Path(_need(rest, "export <path>")))
            print(f"recording: {path}", file=sys.stderr)
        elif command == "recording":
            from .api import load_recording

            _emit(load_recording(Path(_need(rest, "recording <path>"))), as_json)
        else:
            _print_error("cli_error", f"未知命令 {command}，输入 help 查看命令")
    except PlatoonError as exc:
        _print_error(exc.code, exc.reason or str(exc))
    except (OSError, ValueError) as exc:
        _print_error("cli_error", str(exc))
    return True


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
