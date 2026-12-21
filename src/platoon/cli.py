"""Platoon 命令行入口：启动组织、下发任务、查询状态。

``cli.py`` 保留入口、可打桩的 ``run`` 命令与向后兼容的 re-export；参数解析、
共享工具、子命令实现与交互 shell 已拆到 ``cli_parser`` / ``cli_common`` /
``cli_commands`` / ``cli_shell``。
"""

from __future__ import annotations

import argparse
import sys

from .cli_commands import (
    _cmd_accept,
    _cmd_approvals,
    _cmd_audit,
    _cmd_compare,
    _cmd_errors,
    _cmd_invitations,
    _cmd_invite,
    _cmd_members,
    _cmd_permissions,
    _cmd_remove,
    _cmd_replay,
    _cmd_revoke,
    _cmd_role,
    _cmd_serve,
    _cmd_takeover,
    _cmd_template,
    _cmd_validate,
    _membership_registry,
    _print_comparison,
    _ReplayGuard,
)
from .cli_common import (
    _ERROR_HINTS,
    _HELP,
    _TERMINAL,
    EXIT_CONTRACT_ERROR,
    EXIT_INTERRUPTED,
    EXIT_LOCAL_ERROR,
    EXIT_OK,
    EXIT_TIMEOUT,
    ScriptedFileModel,
    _emit,
    _export_if_requested,
    _hint_for,
    _install_signal_handlers,
    _load_scripts,
    _maybe_json,
    _need,
    _parse_audit_filters,
    _parse_submit,
    _print_error,
    _wait_for_state,
)
from .cli_parser import (
    _MAIN_EPILOG,
    _add_command,
    _add_membership_args,
    _add_remote_args,
    _ArgumentParser,
    _build_parser,
    _finite_float,
    _iso_time,
    _non_negative_int,
    _non_negative_seconds,
    _port_number,
    _positive_int,
    _positive_seconds,
    _server_url,
    _ttl_seconds,
)
from .cli_shell import (
    _default_actor,
    _dispatch,
    _print_banner,
    _repl,
    _ShellState,
)
from .errors import PlatoonError, exit_code_for

__all__ = [
    "EXIT_CONTRACT_ERROR",
    "EXIT_INTERRUPTED",
    "EXIT_LOCAL_ERROR",
    "EXIT_OK",
    "EXIT_TIMEOUT",
    "_ERROR_HINTS",
    "_HELP",
    "_MAIN_EPILOG",
    "_TERMINAL",
    "ScriptedFileModel",
    "_ArgumentParser",
    "_ReplayGuard",
    "_ShellState",
    "_add_command",
    "_add_membership_args",
    "_add_remote_args",
    "_build_parser",
    "_cmd_accept",
    "_cmd_approvals",
    "_cmd_audit",
    "_cmd_compare",
    "_cmd_errors",
    "_cmd_invitations",
    "_cmd_invite",
    "_cmd_members",
    "_cmd_permissions",
    "_cmd_remove",
    "_cmd_replay",
    "_cmd_revoke",
    "_cmd_role",
    "_cmd_run",
    "_cmd_serve",
    "_cmd_takeover",
    "_cmd_template",
    "_cmd_validate",
    "_default_actor",
    "_dispatch",
    "_emit",
    "_export_if_requested",
    "_finite_float",
    "_hint_for",
    "_install_signal_handlers",
    "_iso_time",
    "_load_scripts",
    "_maybe_json",
    "_membership_registry",
    "_need",
    "_non_negative_int",
    "_non_negative_seconds",
    "_parse_audit_filters",
    "_parse_submit",
    "_port_number",
    "_positive_int",
    "_positive_seconds",
    "_print_banner",
    "_print_comparison",
    "_print_error",
    "_repl",
    "_server_url",
    "_ttl_seconds",
    "_wait_for_state",
    "main",
]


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
        if args.command == "template":
            return _cmd_template(args)
        if args.command == "run":
            return _cmd_run(args)
        if args.command == "replay":
            return _cmd_replay(args)
        if args.command == "compare":
            return _cmd_compare(args)
        if args.command == "errors":
            return _cmd_errors(args)
        if args.command == "serve":
            return _cmd_serve(args)
        if args.command == "approvals":
            return _cmd_approvals(args)
        if args.command == "takeover":
            return _cmd_takeover(args)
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
        _print_error(exc.code, exc.reason or str(exc), hint=getattr(exc, "hint", None))
        return exit_code_for(exc.code)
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


def _cmd_run(args: argparse.Namespace) -> int:
    from .api import launch

    # 参数错误在启动组织之前失败：否则会先创建 record_dir / worktree 再退出。
    if args.submit is not None:
        if not args.to:
            _print_error("cli_error", "--submit 需要同时提供 --to")
            return EXIT_CONTRACT_ERROR
        if not args.submit.strip():
            _print_error("cli_error", "--submit 不能为空")
            return EXIT_CONTRACT_ERROR

    scripts = _load_scripts(args.script) if args.script is not None else {}
    model = ScriptedFileModel(scripts)
    args.record_dir.mkdir(parents=True, exist_ok=True)
    org = launch(args.spec, model=model, llm=None, record_dir=args.record_dir)
    try:
        if args.submit is not None:
            task_id = org.submit(
                args.submit,
                args.acceptance,
                args.to,
                actor=args.actor,
                priority=args.priority,
                deadline=args.deadline,
            )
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
        # 先停止组织再导出：quit / EOF 与 stop 一样，录制里不应留下“仍在运行”的假象。
        # 已经执行过 stop 时它幂等，不会重复取消。
        org.stop()
        _export_if_requested(org, args)
        return code
    except KeyboardInterrupt:
        _export_if_requested(org, args)
        _print_error("interrupted", "已中断，组织已停止")
        return EXIT_INTERRUPTED
    finally:
        org.stop()
