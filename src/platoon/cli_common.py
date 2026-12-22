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

from .error_hints import _ERROR_HINTS as _ERROR_HINTS
from .error_hints import _hint_for
from .errors import ACTION_NAMES
from .errors import EXIT_CONTRACT_ERROR as EXIT_CONTRACT_ERROR
from .errors import EXIT_INTERRUPTED as EXIT_INTERRUPTED
from .errors import EXIT_LOCAL_ERROR as EXIT_LOCAL_ERROR
from .errors import EXIT_OK as EXIT_OK
from .errors import EXIT_TIMEOUT as EXIT_TIMEOUT

if TYPE_CHECKING:
    from .org import Org

_TERMINAL = {"succeeded", "failed", "cancelled"}

# 退出码常量从错误码目录导入并在这里保持向后兼容的 re-export。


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
                ids = "、".join(str(task["id"]) for task in waiting[:3])
                more = " 等" if len(waiting) > 3 else ""
                reason = str(first.get("reason") or "等待人工接管")
                if len(reason) > 80:
                    reason = reason[:77] + "..."
                print(
                    f"approval_required: {len(waiting)} 个任务正在等待人工审批"
                    f"（{ids}{more}）；原因：{reason}。"
                    f"请在交互式 shell 中运行 approvals 查看列表，"
                    f"再用 takeover {first['id']} continue|deliver|cancel 处理；"
                    f"`--submit --wait` 进程退出后不会保留本次任务状态。",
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


_SUBMIT_OPTIONS = frozenset({"--to", "-t", "--acceptance", "-a", "--priority", "-p", "--deadline"})


def _parse_submit(tokens: list[str]) -> tuple[str, str, str, int, str | None]:
    to: str | None = None
    acceptance = ""
    priority = 0
    deadline: str | None = None
    goal: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token in _SUBMIT_OPTIONS:
            if index + 1 >= len(tokens) or tokens[index + 1] in _SUBMIT_OPTIONS:
                raise ValueError(f"{token} 需要参数")
            value = tokens[index + 1]
            if token in {"--to", "-t"}:
                to = value
            elif token in {"--acceptance", "-a"}:
                acceptance = value
            elif token in {"--priority", "-p"}:
                try:
                    priority = int(value)
                except ValueError as exc:
                    raise ValueError(f"--priority 必须是整数：{value!r}") from exc
            else:
                deadline = value
            index += 2
            continue
        goal.append(token)
        index += 1
    if to is None:
        raise ValueError(
            "用法：submit --to <role> [--acceptance <text>] [--priority <int>] [--deadline <ISO>] <goal>"
        )
    goal_text = " ".join(goal)
    if not goal_text.strip():
        raise ValueError("submit 需要目标描述")
    return goal_text, acceptance, to, priority, deadline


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
    submit --to <role> [--acceptance <text>] [--priority <int>] [--deadline <ISO>] <goal>
                               下发任务
    cancel <id>                取消任务
    takeover <id> <continue|deliver|cancel> [payload]
                               人工接管
    approvals                  等待人工接管的任务
    supervisor                 监督状态
    violations <agent>         违规次数
  查询
    received <agent>           查看 agent 收到的频道消息
    experiences <agent>        查看 agent 的经验库
    evolutions <agent>         查看 agent 的进化提案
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
