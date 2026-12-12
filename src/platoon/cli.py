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
    return parser


def _cmd_validate(args: argparse.Namespace) -> int:
    from .spec import load_spec

    spec = load_spec(args.spec)
    summary = {
        "org": spec.name,
        "roles": list(spec.roles),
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
            task_id = org.submit(args.submit, args.acceptance, args.to)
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
            code = _repl(org, as_json=args.json)
        else:
            _print_banner(org)
            code = _repl(org, as_json=args.json)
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


def _repl(org: Org, *, as_json: bool) -> int:
    while True:
        if sys.stdin.isatty():
            try:
                line = input("platoon> ")
            except EOFError:
                return 0
        else:
            line = sys.stdin.readline()
            if not line:
                return 0
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        keep_going = _dispatch(org, line, as_json=as_json)
        if not keep_going:
            return 0


def _dispatch(org: Org, line: str, *, as_json: bool) -> bool:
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
            task_id = org.submit(goal, acceptance, to)
            _emit({"task": task_id, **org.task(task_id)}, as_json)
        elif command == "cancel":
            org.cancel(_need(rest, "cancel <id>"))
            _emit({"cancelled": rest[0]}, as_json)
        elif command == "takeover":
            if len(rest) < 2:
                raise ValueError("用法：takeover <id> <continue|deliver|cancel> [payload]")
            payload: Any = None
            if len(rest) > 2:
                payload = _maybe_json(" ".join(rest[2:]))
            org.takeover(rest[0], rest[1], payload)
            _emit(org.task(rest[0]), as_json)
        elif command == "publish":
            if len(rest) < 2:
                raise ValueError("用法：publish <channel> <json-or-text>")
            org.publish(rest[0], _maybe_json(" ".join(rest[1:])))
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
  export <path>              导出录制
  recording <path>           读取录制摘要
  stop / quit                停止组织并退出
"""
