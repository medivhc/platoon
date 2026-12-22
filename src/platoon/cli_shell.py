"""CLI 交互式 shell 与命令分发。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .cli_common import (
    _HELP,
    EXIT_OK,
    _emit,
    _maybe_json,
    _need,
    _parse_audit_filters,
    _parse_submit,
    _print_error,
)
from .errors import PlatoonError
from .platforms import split_command_line

if TYPE_CHECKING:
    from .org import Org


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
            waiting = org.approvals()
            if not waiting and not as_json:
                print("没有等待人工审批的任务。")
            else:
                _emit(waiting, as_json)
                if not as_json:
                    print(
                        "提示：用 takeover <id> continue|deliver|cancel 处理；"
                        "多个任务可先按 reason 判断优先级。"
                    )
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
            goal, acceptance, to, priority, deadline = _parse_submit(rest)
            task_id = org.submit(
                goal,
                acceptance,
                to,
                actor=current,
                priority=priority,
                deadline=deadline,
            )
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
        elif command == "experiences":
            _emit(org.experiences(_need(rest, "experiences <agent>")), as_json)
        elif command == "evolutions":
            _emit(org.evolutions(_need(rest, "evolutions <agent>")), as_json)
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
