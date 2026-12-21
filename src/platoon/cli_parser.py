"""CLI 参数解析与输入校验。"""

from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path
from typing import Any, NoReturn
from urllib.parse import urlsplit

from . import __version__
from .cli_common import EXIT_CONTRACT_ERROR
from .env import get_env
from .errors import ERROR_CATEGORIES, TASK_STATES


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


def _integer(text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"必须是整数：{text!r}") from exc
    return value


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


def _server_url(text: str) -> str:
    """校验远程审批命令的 ``--url``：只接受服务根地址。"""
    value = text.strip()
    if not value:
        raise argparse.ArgumentTypeError("URL 不能为空")
    if "://" not in value:
        value = f"http://{value}"
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise argparse.ArgumentTypeError("必须是 http:// 或 https:// URL，例如 http://127.0.0.1:8080")
    if parts.path not in {"", "/"} or parts.query or parts.fragment:
        raise argparse.ArgumentTypeError("URL 只应包含协议、主机与端口，例如 http://127.0.0.1:8080")
    return value.rstrip("/")


_MAIN_EPILOG = """\
命令分组：
  组织与任务
    validate   校验组织声明
    template   从内置模板生成组织声明
    run        启动组织，可选下发任务并等待
  录制与回放
    replay     确定性回放一份录制
    compare    用同一份录制对比配置变更的影响
  渠道
    serve      启动 HTTP / webhook 渠道
  远程审批
    approvals  查看运行中服务的待审批任务
    takeover   对运行中服务执行人工接管
  成员管理
    members      列出组织成员
    invitations  列出成员邀请
    invite       邀请成员
    accept       接受成员邀请
    revoke       撤销成员邀请
    remove       移除成员
    role         修改成员角色
    audit        查询审计日志
    permissions  显示角色权限矩阵
  契约
    errors     列出稳定错误码与退出码

示例：
  platoon validate examples/demo/org.yaml
  platoon template software-team --output org.yaml
  platoon run examples/demo/org.yaml --script examples/demo/turns.yaml --submit "目标" --to pm --wait 10
  platoon replay examples/demo/run.json --json
  platoon compare examples/demo/run.json --org examples/demo/org.yaml
  platoon serve examples/demo/org.yaml --script examples/demo/turns.yaml --port 8080
  platoon approvals --url http://127.0.0.1:8080
  platoon takeover t2 continue "补上错误处理" --url http://127.0.0.1:8080
  platoon errors --category member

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


def _add_remote_args(parser: argparse.ArgumentParser) -> None:
    """远程审批命令共用的服务地址、令牌、超时与输出参数。"""
    parser.add_argument(
        "--url",
        type=_server_url,
        default=get_env("API_URL", "http://127.0.0.1:8080"),
        help="运行中 platoon serve 的地址；默认读取 PLATOON_API_URL 或 http://127.0.0.1:8080",
    )
    parser.add_argument(
        "--token",
        default=get_env("API_TOKEN"),
        help="共享访问令牌；默认读取 PLATOON_API_TOKEN，未设置则不发送鉴权头",
    )
    parser.add_argument(
        "--timeout",
        type=_positive_seconds,
        default=10.0,
        metavar="SECONDS",
        help="HTTP 请求超时秒数；默认 10",
    )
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

    template = _add_command(
        sub,
        "template",
        "从内置模板生成组织声明",
        [
            "platoon template --list",
            "platoon template software-team --output org.yaml",
        ],
    )
    template.add_argument("name", nargs="?", help="模板名；省略时必须使用 --list")
    template.add_argument("--list", action="store_true", dest="list_templates", help="列出内置模板")
    template.add_argument(
        "--output",
        type=Path,
        metavar="PATH",
        help="写入文件路径；省略时把声明输出到标准输出（不自动创建父目录）",
    )
    template.add_argument("--force", action="store_true", help="目标文件已存在时覆盖")
    template.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    # 让命令实现能在参数组合校验失败时复用子解析器的统一参数错误契约。
    template.set_defaults(_parser=template)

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
        "--priority",
        type=_integer,
        default=0,
        metavar="INT",
        help="任务优先级，整数，数值越大越先执行；默认 0",
    )
    run.add_argument(
        "--deadline",
        type=_iso_time,
        default=None,
        metavar="ISO_TIME",
        help="任务截止时间（ISO 8601，如 2026-12-22T08:00:00Z）；同级任务更早截止优先",
    )
    run.add_argument(
        "--wait",
        type=_non_negative_seconds,
        default=None,
        metavar="SECONDS",
        help="等待任务的秒数；默认 5 秒，必须是有限非负数",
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
        default=get_env("API_TOKEN"),
        help="共享访问令牌；默认读取 PLATOON_API_TOKEN，未设置则不鉴权",
    )
    serve.add_argument("--export", type=Path, help="退出前导出录制")
    serve.add_argument("--json", action="store_true", help="启动信息以 JSON 输出")

    approvals = _add_command(
        sub,
        "approvals",
        "查看运行中服务的待审批任务",
        [
            "platoon approvals",
            "platoon approvals --url http://127.0.0.1:8080 --json",
        ],
    )
    _add_remote_args(approvals)

    takeover = _add_command(
        sub,
        "takeover",
        "对运行中的 HTTP 服务执行人工接管",
        [
            'platoon takeover t2 continue "补上错误处理"',
            'platoon takeover t2 deliver \'{"artifact": "human.py"}\' --json',
            "platoon takeover t2 cancel --url http://127.0.0.1:8080",
        ],
    )
    takeover.add_argument("task_id", help="任务 ID")
    takeover.add_argument(
        "decision",
        choices=["continue", "deliver", "cancel"],
        help="接管决策：继续、人工交付或取消",
    )
    takeover.add_argument(
        "payload",
        nargs="*",
        help="continue 的指示文本，或 deliver 的 JSON；可写多个词",
    )
    takeover.add_argument(
        "--as",
        dest="actor",
        metavar="MEMBER",
        help="以哪个组织成员身份接管；省略时由服务端使用默认 owner",
    )
    _add_remote_args(takeover)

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

    errors_command = _add_command(
        sub,
        "errors",
        "列出稳定错误码与退出码",
        [
            "platoon errors",
            "platoon errors --category member",
            "platoon errors --json",
        ],
    )
    errors_command.add_argument("--category", choices=list(ERROR_CATEGORIES), help="只看某个分类")
    errors_command.add_argument("--json", action="store_true", help="以 JSON 输出结果")

    return parser, sub
