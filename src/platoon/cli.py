"""Platoon 命令行入口：启动组织、下发任务、查询状态。"""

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

from . import __version__
from .errors import ACTION_NAMES, TASK_STATES, PlatoonError
from .platforms import split_command_line

if TYPE_CHECKING:
    from .org import Org

# 启动路径优化：``platoon --version`` / ``--help`` / ``validate`` 不应为一个版本号
# 拉起整套 org、agent、LLM 与 YAML 实现。重模块（api/org/spec/yaml）改为在真正执行
# 命令时再导入，模块加载阶段只保留 argparse 与错误常量。

_TERMINAL = {"succeeded", "failed", "cancelled"}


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
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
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
        return 2
    except KeyboardInterrupt:
        _print_error("interrupted", "已中断")
        return 130
    except (OSError, ValueError) as exc:
        _print_error("cli_error", str(exc))
        return 1
    finally:
        from .tracing import shutdown

        shutdown()
    return 1


def _add_membership_args(parser: argparse.ArgumentParser, *, json_flag: bool = True) -> None:
    parser.add_argument("spec", type=Path, help="组织声明")
    parser.add_argument("--record-dir", type=Path, default=Path("recordings"))
    parser.add_argument("--as", dest="actor", metavar="MEMBER", help="以哪个成员身份执行")
    if json_flag:
        parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="platoon", description="像公司一样组织 agent")
    parser.add_argument("--version", action="version", version=f"platoon {__version__}")
    sub = parser.add_subparsers(dest="command")

    validate = sub.add_parser("validate", help="校验组织声明")
    validate.add_argument("spec", type=Path)
    validate.add_argument("--json", action="store_true", help="以 JSON 输出结果")

    run = sub.add_parser("run", help="启动一个组织")
    run.add_argument("spec", type=Path)
    run.add_argument("--script", type=Path, help="scripted 回合脚本（YAML/JSON）")
    run.add_argument("--record-dir", type=Path, default=Path("recordings"))
    run.add_argument("--submit", metavar="GOAL", help="启动后立即下发一个目标")
    run.add_argument("--acceptance", default="", help="目标的验收标准")
    run.add_argument("--to", metavar="ROLE", help="目标交给哪个角色")
    run.add_argument("--wait", type=float, default=None, metavar="SECONDS", help="等待任务的秒数")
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

    replay = sub.add_parser("replay", help="确定性回放一份录制")
    replay.add_argument("recording", type=Path)
    replay.add_argument(
        "--task",
        dest="task_ids",
        action="append",
        metavar="ID",
        help="只输出指定任务，可重复",
    )
    replay.add_argument("--json", action="store_true", help="以 JSON 输出结果")

    compare = sub.add_parser("compare", help="用同一份录制对比配置变更的影响")
    compare.add_argument("recording", type=Path)
    compare.add_argument("--org", dest="spec", type=Path, help="候选组织声明；默认用录制中的声明")
    compare.add_argument("--script", type=Path, help="候选 scripted 回合脚本；默认沿用录制回合")
    compare.add_argument("--json", action="store_true", help="以 JSON 输出结果")

    serve = sub.add_parser("serve", help="启动 HTTP / webhook 渠道")
    serve.add_argument("spec", type=Path)
    serve.add_argument("--script", type=Path, help="scripted 回合脚本（YAML/JSON）")
    serve.add_argument("--record-dir", type=Path, default=Path("recordings"))
    serve.add_argument("--host", default="127.0.0.1", help="监听地址，默认 127.0.0.1")
    serve.add_argument("--port", type=int, default=8080, help="监听端口；0 表示由系统分配")
    serve.add_argument(
        "--token",
        default=os.environ.get("PLATOON_API_TOKEN"),
        help="共享访问令牌；默认读取 PLATOON_API_TOKEN，未设置则不鉴权",
    )
    serve.add_argument("--export", type=Path, help="退出前导出录制")
    serve.add_argument("--json", action="store_true", help="启动信息以 JSON 输出")

    members = sub.add_parser("members", help="列出组织成员")
    _add_membership_args(members)

    invitations = sub.add_parser("invitations", help="列出成员邀请")
    _add_membership_args(invitations)
    invitations.add_argument("--status", choices=["pending", "accepted", "revoked", "expired"])

    invite = sub.add_parser("invite", help="邀请一名成员")
    _add_membership_args(invite)
    invite.add_argument("name", help="被邀请成员名")
    invite.add_argument("--role", default="member", choices=["owner", "admin", "member"])
    invite.add_argument("--ttl", type=float, default=None, metavar="SECONDS", help="邀请有效期秒数")

    accept = sub.add_parser("accept", help="接受成员邀请")
    _add_membership_args(accept)
    accept.add_argument("token", help="邀请 token")

    revoke = sub.add_parser("revoke", help="撤销成员邀请")
    _add_membership_args(revoke)
    revoke.add_argument("token", help="邀请 token")

    remove = sub.add_parser("remove", help="移除成员")
    _add_membership_args(remove)
    remove.add_argument("name", help="成员名")

    role = sub.add_parser("role", help="修改成员角色（仅 owner）")
    _add_membership_args(role)
    role.add_argument("name", help="成员名")
    role.add_argument("role", choices=["owner", "admin", "member"])

    audit = sub.add_parser("audit", help="查询审计日志（仅 owner/admin）")
    _add_membership_args(audit)
    audit.add_argument("--action", dest="action_filter", help="按动作过滤")
    audit.add_argument("--actor", dest="actor_filter", help="按操作成员过滤")
    audit.add_argument("--target", help="按目标过滤")
    audit.add_argument("--outcome", choices=["ok", "denied", "rejected"], help="按结果过滤")
    audit.add_argument("--since", help="只显示该 ISO 时间之后的条目")
    audit.add_argument("--limit", type=int, help="最多返回最近 N 条")

    permissions = sub.add_parser("permissions", help="显示角色权限矩阵")
    _add_membership_args(permissions)

    return parser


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
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    from .api import launch

    # 参数错误在启动组织之前失败：否则会先创建 record_dir / worktree 再退出。
    if args.submit and not args.to:
        _print_error("cli_error", "--submit 需要同时提供 --to")
        return 2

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
                return 3
            _export_if_requested(org, args)
            _emit(org.task(task_id), args.json)
            return 0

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
        return 130
    finally:
        org.stop()


def _cmd_serve(args: argparse.Namespace) -> int:
    from .api import launch
    from .httpapi import create_server

    scripts = _load_scripts(args.script) if args.script is not None else {}
    model = ScriptedFileModel(scripts)
    args.record_dir.mkdir(parents=True, exist_ok=True)
    org = launch(args.spec, model=model, llm=None, record_dir=args.record_dir)
    server = create_server(org, host=args.host, port=args.port, token=args.token)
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
    return 0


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

    recorded = load_recording(args.recording)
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
        return 0
    finally:
        if org is not None:
            org.stop()


def _cmd_compare(args: argparse.Namespace) -> int:
    from .api import compare

    model = ScriptedFileModel(_load_scripts(args.script)) if args.script is not None else None
    result = {"recording": str(args.recording), **compare(args.recording, spec=args.spec, model=model)}
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        _print_comparison(result)
    return 0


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
                return 0
        else:
            line = sys.stdin.readline()
            if not line:
                return 0
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if not _dispatch(org, line, as_json=as_json, state=state):
            return 0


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
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(str(exc)) from exc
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


def _print_error(code: str, reason: str) -> None:
    print(f"{code}: {reason}", file=sys.stderr)


_HELP = """\
命令：
  agents                     列出 agent
  tree                       汇报树
  tasks                      全部任务
  task <id>                  查询任务
  submit --to <role> [--acceptance <text>] <goal>
                             下发任务
  cancel <id>                取消任务
  takeover <id> <continue|deliver|cancel> [payload]
                             人工接管
  publish <channel> <json>   向频道发布
  received <agent>           查看 agent 收到的频道消息
  kb <key>                   读取共享知识
  budget [agent]             查询预算
  usage [agent]              查询预算与用量明细
  supervisor                 监督状态
  violations <agent>         违规次数
  approvals                  等待人工接管的任务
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
  audit [--action A] [--actor M] [--target T] [--outcome O] [--since ISO] [--limit N]
                             查询审计日志（owner/admin）
  export <path>              导出录制
  recording <path>           读取录制摘要
  stop / quit                停止组织并退出
"""
