"""CLI 子命令实现（除需要保留在 ``cli.py`` 的可打桩 ``run`` 外）。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import __version__
from .cli_common import (
    EXIT_CONTRACT_ERROR,
    EXIT_LOCAL_ERROR,
    EXIT_OK,
    ScriptedFileModel,
    _emit,
    _export_if_requested,
    _load_scripts,
    _maybe_json,
    _print_error,
)

if TYPE_CHECKING:
    from .org import Org


def _cmd_errors(args: argparse.Namespace) -> int:
    """列出稳定错误码目录（F-CLI-010）。"""
    from .errors import ERROR_CATALOG

    specs = [spec for spec in ERROR_CATALOG if args.category is None or spec.category == args.category]
    if args.json:
        _emit(
            {
                "version": __version__,
                "total": len(specs),
                "errors": [spec.as_dict() for spec in specs],
            },
            True,
        )
        return EXIT_OK
    print(f"错误码目录（{len(specs)} 个）")
    for spec in specs:
        http = "-" if spec.http_status is None else str(spec.http_status)
        print(f"{spec.code:<26} {spec.category:<10} exit={spec.exit_code:<3} http={http:<3} {spec.summary}")
    return EXIT_OK


def _cmd_validate(args: argparse.Namespace) -> int:
    from .spec import load_spec

    spec = load_spec(args.spec)
    summary = {
        "org": spec.name,
        "roles": list(spec.roles),
        "members": list(spec.members),
        "knowledge": list(spec.knowledge),
        "workspace": str(spec.workspace.repo) if spec.workspace is not None else None,
        # F-AGENT-002：档位名 -> 实际模型名；角色写档位名时这里能看到真正生效的模型。
        "models": dict(spec.models),
        "effective_models": {name: spec.model_for(name) for name in spec.roles},
        "lifecycle": {
            "idle_timeout_s": spec.lifecycle.idle_timeout_s,
            "effective_idle_timeout_s": {
                name: spec.effective_idle_timeout_s(name) for name in spec.roles
            },
        },
    }
    _emit(summary, as_json=args.json)
    return EXIT_OK


def _cmd_template(args: argparse.Namespace) -> int:
    """列出内置模板或生成组织声明（F-ORG-005）。"""
    from .templates import get_template, list_templates, template_names

    parser = getattr(args, "_parser", None)
    if parser is None:
        raise RuntimeError("template 子命令缺少参数解析器")
    if args.list_templates:
        if args.name is not None or args.output is not None or args.force:
            parser.error("--list 不能与模板名、--output 或 --force 一起使用")
        entries = list_templates()
        if args.json:
            _emit({"templates": entries}, True)
            return EXIT_OK
        print(f"内置模板（{len(entries)} 个）")
        for item in entries:
            roles = ", ".join(str(role) for role in item["roles"])
            print(f"{item['name']}  {item['title']}  角色：{roles}")
            print(f"  {item['description']}")
            print(f"  用法：platoon template {item['name']} --output org.yaml")
        return EXIT_OK

    if args.name is None:
        parser.error("需要提供模板名，或使用 --list 查看全部内置模板")
    if args.name not in template_names():
        parser.error(f"未知模板：{args.name}；可用模板：{', '.join(template_names())}")
    if args.force and args.output is None:
        parser.error("--force 只能与 --output 一起使用")

    template = get_template(args.name)
    payload = {
        "template": template.name,
        "org": template.org,
        "roles": list(template.roles),
        "output": None if args.output is None else str(args.output),
        "content": template.content,
    }
    if args.output is None:
        if args.json:
            _emit(payload, True)
        else:
            sys.stdout.write(template.content)
        return EXIT_OK

    target = Path(args.output)
    if target.is_dir():
        _print_error(
            "cli_error",
            f"目标路径是一个目录：{target}",
            hint="--output 需要一个文件路径，例如 `--output org.yaml`。",
        )
        return EXIT_LOCAL_ERROR
    if target.exists() and not args.force:
        _print_error(
            "cli_error",
            f"目标文件已存在：{target}",
            hint="换一个输出路径，或加 `--force` 覆盖现有文件；覆盖前请确认文件内容。",
        )
        return EXIT_LOCAL_ERROR
    try:
        target.write_text(template.content, encoding="utf-8")
    except OSError as exc:
        _print_error(
            "cli_error",
            f"无法写入组织声明：{exc}",
            hint="检查 --output 的父目录是否存在、是否有写权限，以及目标路径不是目录。",
        )
        return EXIT_LOCAL_ERROR
    if args.json:
        _emit(payload, True)
    else:
        print(f"已生成组织声明：{target}（模板：{template.name}）")
    return EXIT_OK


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


def _format_approvals(waiting: list[dict[str, Any]]) -> str:
    """把审批列表渲染成可直接照着执行的下一步提示。"""
    lines = [f"等待人工审批的任务（{len(waiting)} 个）"]
    for item in waiting:
        task_id = str(item.get("id", ""))
        rejections = int(item.get("rejections", 0) or 0)
        lines.append("")
        lines.append(f"- {task_id}  状态 {item.get('state')}  打回 {rejections} 次")
        reason = item.get("reason")
        if reason:
            lines.append(f"  原因：{reason}")
        actions = item.get("actions")
        if isinstance(actions, list) and actions:
            hints: list[str] = []
            for action in actions:
                if not isinstance(action, dict) or not action.get("decision"):
                    continue
                decision = str(action["decision"])
                hints.append(f"{decision}（需要 payload）" if action.get("requires_payload") else decision)
            if hints:
                lines.append(f"  可选决策：{' / '.join(hints)}")
        lines.append("  下一步：")
        lines.append(f'    platoon takeover {task_id} continue "<指示>"')
        lines.append(f'    platoon takeover {task_id} deliver \'{{"artifact": "..."}}\'')
        lines.append(f"    platoon takeover {task_id} cancel")
    lines.append("")
    lines.append(
        "提示：用 platoon takeover <id> continue|deliver|cancel 处理；多个任务可先按 reason 判断优先级。"
    )
    lines.append("提示：需要把操作归因到具体成员时加 `--as <成员>`；`--json` 输出原始字段。")
    return "\n".join(lines)


def _cmd_approvals(args: argparse.Namespace) -> int:
    """远程列出等待人工接管的任务（F-CLI-011）。"""
    from .remote import approvals as fetch_approvals

    page = fetch_approvals(args.url, token=args.token, timeout=args.timeout)
    if args.json:
        _emit(page, True)
        return EXIT_OK

    waiting = page.get("approvals")
    if not isinstance(waiting, list) or not waiting:
        print("没有等待人工审批的任务。")
        return EXIT_OK
    print(_format_approvals(waiting))
    return EXIT_OK


def _takeover_payload(decision: str, tokens: list[str]) -> tuple[Any, str | None]:
    """把位置参数转成接管 payload；返回 ``(payload, 错误提示)``。"""
    text = " ".join(tokens).strip()
    if decision == "continue":
        if not text:
            return None, "takeover continue 需要 payload 指示，例如 `takeover t2 continue 补上错误处理`"
        return text, None
    if decision == "deliver":
        if not text:
            return None, 'takeover deliver 需要 payload，例如 `takeover t2 deliver \'{"artifact": "x"}\'`'
        return _maybe_json(text), None
    return None, None


def _cmd_takeover(args: argparse.Namespace) -> int:
    """远程执行一次人工接管（F-CLI-011）。"""
    from .remote import takeover as remote_takeover

    payload, error = _takeover_payload(args.decision, args.payload)
    if error is not None:
        _print_error("cli_error", error)
        return EXIT_CONTRACT_ERROR
    snapshot = remote_takeover(
        args.url,
        args.task_id,
        args.decision,
        payload,
        actor=args.actor,
        token=args.token,
        timeout=args.timeout,
    )
    if args.json:
        _emit(snapshot, True)
        return EXIT_OK
    print(f"已接管 {args.task_id}（{args.decision}）：{snapshot.get('state', 'unknown')}")
    result = snapshot.get("result")
    if result is not None:
        print(f"结果：{json.dumps(result, ensure_ascii=False, sort_keys=True)}")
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
