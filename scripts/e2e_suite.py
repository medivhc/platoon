#!/usr/bin/env python3
"""统一 e2e 验收套件入口：依次运行安装旅程、smoke、成员流与发布验收。

用法::

    python scripts/e2e_suite.py
    python scripts/e2e_suite.py --profile quick
    python scripts/e2e_suite.py --only smoke,members --json
    python scripts/e2e_suite.py --skip journey --report /tmp/e2e-suite.md
    python scripts/e2e_suite.py --list

``full`` 套件覆盖 P48/P49 合入的验收脚本：

- ``journey``：``scripts/journey_e2e.py``（安装 → 组织 → 下发 → 审批 → 回放）
- ``smoke``：``scripts/smoke_e2e.py --source``（init → turn → task → replay）
- ``members``：``scripts/members_e2e.py --source``（邀请 → 接受 → 角色/审计 → 分页 → 撤销）
- ``release``：``scripts/e2e_release.py``（录制、回放、错误恢复与运行期恢复）

``quick`` 只跑源码模式的 ``smoke`` 与 ``members``，用于快速回归。套件只编排已有脚本，
不复制其内部逻辑；任一子套件失败则总体返回 1。
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPORT = ROOT / "docs" / "acceptance" / "p58-e2e-suite.md"

QUICK_STEPS = ("smoke", "members")
FULL_STEPS = ("journey", "smoke", "members", "release")
PROFILES: dict[str, tuple[str, ...]] = {
    "quick": QUICK_STEPS,
    "full": FULL_STEPS,
}

STATUS_LABELS = {
    "passed": "通过",
    "failed": "失败",
    "timeout": "超时",
    "error": "错误",
    "skipped": "跳过",
    "planned": "计划",
}
FAILURE_STATUSES = {"failed", "timeout", "error"}


@dataclass(frozen=True)
class Context:
    """一次套件运行的上下文。"""

    python: str
    report_dir: Path
    keep_reports: bool = False


@dataclass(frozen=True)
class Step:
    """一个被编排的验收脚本。"""

    id: str
    title: str
    description: str
    report_name: str
    command: Callable[[Context], list[str]]
    timeout: int = 600


@dataclass
class StepResult:
    """子套件的实际执行结果。"""

    step: Step
    command: list[str]
    status: str
    exit_code: int | None = None
    duration_s: float = 0.0
    output_tail: str = ""
    report: str | None = None
    summary: dict[str, Any] | None = None


def _steps() -> dict[str, Step]:
    """返回四个验收脚本的编排表；顺序由模块级元组控制。"""

    def report(ctx: Context, name: str) -> str:
        return str(ctx.report_dir / name)

    return {
        "journey": Step(
            id="journey",
            title="完整用户旅程",
            description="安装 → 创建组织 → 下发 → 审批/返工 → 回放",
            report_name="journey.md",
            command=lambda ctx: [
                ctx.python,
                str(ROOT / "scripts" / "journey_e2e.py"),
                "--python",
                ctx.python,
                "--report",
                report(ctx, "journey.md"),
                "--json",
            ],
            timeout=900,
        ),
        "smoke": Step(
            id="smoke",
            title="源码 smoke",
            description="init → turn → task → replay",
            report_name="smoke.md",
            command=lambda ctx: [
                ctx.python,
                str(ROOT / "scripts" / "smoke_e2e.py"),
                "--source",
                "--report",
                report(ctx, "smoke.md"),
                "--json",
            ],
            timeout=300,
        ),
        "members": Step(
            id="members",
            title="成员流验收",
            description="邀请 → 接受页 → 角色/审计 → 分页筛选 → 过期/撤销",
            report_name="members.md",
            command=lambda ctx: [
                ctx.python,
                str(ROOT / "scripts" / "members_e2e.py"),
                "--source",
                "--report",
                report(ctx, "members.md"),
                "--json",
            ],
            timeout=600,
        ),
        "release": Step(
            id="release",
            title="发布端到端验收",
            description="录制 → 回放 → 错误路径 → 运行期故障恢复",
            report_name="release.md",
            command=lambda ctx: [
                ctx.python,
                str(ROOT / "scripts" / "e2e_release.py"),
                "--report",
                report(ctx, "release.md"),
                "--json",
            ],
            timeout=900,
        ),
    }


def _split_ids(values: Sequence[str]) -> list[str]:
    """支持 ``--only a,b`` 与重复 ``--only a --only b`` 两种写法。"""

    ids: list[str] = []
    for value in values:
        ids.extend(part.strip() for part in value.split(",") if part.strip())
    return list(dict.fromkeys(ids))


def build_plan(
    *,
    profile: str = "full",
    only: Sequence[str] = (),
    skip: Sequence[str] = (),
) -> list[Step]:
    """按 profile / only / skip 生成有序步骤列表。"""

    specs = _steps()
    only_ids = _split_ids(only)
    skip_ids = _split_ids(skip)
    unknown = (set(only_ids) | set(skip_ids)) - set(specs)
    if unknown:
        raise ValueError(f"未知步骤：{', '.join(sorted(unknown))}；可用步骤：{', '.join(FULL_STEPS)}")
    selected = list(only_ids) if only_ids else list(PROFILES[profile])
    selected_set = set(selected)
    skip_set = set(skip_ids)
    ordered = [step_id for step_id in FULL_STEPS if step_id in selected_set and step_id not in skip_set]
    if not ordered:
        raise ValueError("筛选后没有可执行的步骤")
    return [specs[step_id] for step_id in ordered]


def _tail(text: str, limit: int = 4000) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return "…\n" + text[-limit:]


def _environment() -> dict[str, Any]:
    return {
        "python": platform.python_version(),
        "executable": sys.executable,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "repo": str(ROOT),
        "git_head": _git("rev-parse", "--short", "HEAD"),
        "git_branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "git_dirty": bool(_git("status", "--porcelain")),
    }


def _git(*args: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
    except OSError:
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def _env() -> dict[str, str]:
    """统一清理 CI 变量，并让子进程优先使用当前源码树。"""

    env = os.environ.copy()
    env.pop("PLATOON_PENDING", None)
    pythonpath = [str(ROOT / "src"), str(ROOT)]
    if env.get("PYTHONPATH"):
        pythonpath.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _command_for(step: Step, ctx: Context) -> tuple[list[str], str | None]:
    """构造步骤命令；构造失败时返回空命令与可复核的错误说明。"""

    try:
        return step.command(ctx), None
    except Exception as exc:
        return [], f"启动命令失败：{type(exc).__name__}: {exc}"


def _parse_json(text: str) -> dict[str, Any]:
    """解析子脚本的 ``--json`` 输出；容忍前面混入日志行。"""

    text = text.strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = None
        for line in reversed(text.splitlines()):
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                candidate = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(candidate, dict):
                data = candidate
                break
    return data if isinstance(data, dict) else {}


def _kill_process_group(process: subprocess.Popen[str]) -> None:
    """超时后终止整个子进程组，避免 pytest / serve 等孙进程继续运行。"""

    if os.name == "nt":
        process.kill()
        return
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except OSError:
        process.kill()


def _run_step(step: Step, ctx: Context, *, timeout: float | None = None) -> StepResult:
    """执行一个子套件；超时、启动失败与普通失败都转换成结果，不抛异常。"""

    started = time.perf_counter()
    command, command_error = _command_for(step, ctx)
    if command_error is not None:
        return StepResult(
            step=step,
            command=command,
            status="error",
            duration_s=round(time.perf_counter() - started, 3),
            output_tail=_tail(command_error),
        )

    limit = timeout if timeout is not None else step.timeout
    popen_kwargs: dict[str, Any] = {}
    if os.name != "nt":
        popen_kwargs["start_new_session"] = True
    try:
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            env=_env(),
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **popen_kwargs,
        )
    except OSError as exc:
        return StepResult(
            step=step,
            command=command,
            status="error",
            duration_s=round(time.perf_counter() - started, 3),
            output_tail=_tail(str(exc)),
        )

    try:
        stdout, stderr = process.communicate(timeout=limit)
    except subprocess.TimeoutExpired:
        _kill_process_group(process)
        try:
            stdout, stderr = process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate()
        duration = time.perf_counter() - started
        output = "\n".join(part for part in (stdout, stderr) if part)
        return StepResult(
            step=step,
            command=command,
            status="timeout",
            duration_s=round(duration, 3),
            output_tail=_tail(output or f"超过 {limit:g}s 未完成"),
        )

    duration = time.perf_counter() - started
    output = "\n".join(part for part in (stdout, stderr) if part)
    report = ctx.report_dir / step.report_name
    return StepResult(
        step=step,
        command=command,
        status="passed" if process.returncode == 0 else "failed",
        exit_code=process.returncode,
        duration_s=round(duration, 3),
        output_tail=_tail(output),
        report=str(report) if report.is_file() else None,
        summary=_parse_json(stdout),
    )


def execute(
    plan: Sequence[Step],
    ctx: Context,
    *,
    fail_fast: bool = False,
    timeout: float | None = None,
    dry_run: bool = False,
    progress: Callable[[str], None] | None = None,
) -> list[StepResult]:
    """按计划执行；``--fail-fast`` 后的步骤记为跳过而不是伪装成通过。"""

    results: list[StepResult] = []
    stopped = False
    for index, step in enumerate(plan, start=1):
        if progress is not None:
            progress(f"[{index}/{len(plan)}] {step.id} · {step.title}")
        if stopped:
            command, command_error = _command_for(step, ctx)
            results.append(
                StepResult(
                    step=step,
                    command=command,
                    status="error" if command_error is not None else "skipped",
                    output_tail=command_error or "前一步失败，--fail-fast 停止后续步骤",
                )
            )
            continue
        if dry_run:
            command, command_error = _command_for(step, ctx)
            results.append(
                StepResult(
                    step=step,
                    command=command,
                    status="error" if command_error is not None else "planned",
                    output_tail=command_error or "",
                )
            )
            continue
        result = _run_step(step, ctx, timeout=timeout)
        results.append(result)
        if progress is not None:
            progress(f"    {STATUS_LABELS[result.status]} ({result.duration_s:.1f}s)")
        if fail_fast and result.status in FAILURE_STATUSES:
            stopped = True
    return results


def _evidence(result: StepResult) -> str:
    """从子脚本 JSON 摘要里提取一行可读证据。"""

    summary = result.summary or {}
    parts: list[str] = []
    phases = summary.get("phases")
    if isinstance(phases, list) and phases:
        passed = sum(1 for phase in phases if isinstance(phase, dict) and phase.get("ok"))
        parts.append(f"阶段 {passed}/{len(phases)}")
    task = summary.get("task")
    if isinstance(task, dict) and task.get("id"):
        parts.append(f"{task['id']}={task.get('state')}")
        if task.get("result") is not None:
            parts.append(f"result={json.dumps(task['result'], ensure_ascii=False)}")
    replay = summary.get("replay")
    if isinstance(replay, dict) and replay.get("verified") is not None:
        parts.append(f"replay verified={str(replay['verified']).lower()}")
    if summary.get("total") is not None and summary.get("passed") is not None:
        parts.append(f"检查 {summary['passed']}/{summary['total']}")
    return "；".join(parts) or "—"


def _summary(
    results: Sequence[StepResult],
    *,
    profile: str,
    only: Sequence[str],
    skip: Sequence[str],
    dry_run: bool,
    keep_reports: bool,
    started_at: str,
    finished_at: str,
    environment: dict[str, Any],
) -> dict[str, Any]:
    counts = {status: sum(1 for result in results if result.status == status) for status in STATUS_LABELS}
    ok = counts["failed"] == 0 and counts["timeout"] == 0 and counts["error"] == 0
    if not dry_run and counts["planned"]:
        ok = False
    steps: list[dict[str, Any]] = []
    for result in results:
        item: dict[str, Any] = {
            "id": result.step.id,
            "title": result.step.title,
            "description": result.step.description,
            "status": result.status,
            "status_label": STATUS_LABELS[result.status],
            "exit_code": result.exit_code,
            "duration_s": result.duration_s,
            "command": result.command,
            "evidence": _evidence(result),
            "report": result.report,
            "summary": result.summary or {},
        }
        if result.status in FAILURE_STATUSES or result.status == "skipped":
            item["output_tail"] = result.output_tail
        steps.append(item)
    return {
        "ok": ok,
        "dry_run": dry_run,
        "profile": profile,
        "only": list(only),
        "skip": list(skip),
        "keep_reports": keep_reports,
        "started_at": started_at,
        "finished_at": finished_at,
        "environment": environment,
        "total": len(results),
        "passed": counts["passed"],
        "failed": counts["failed"],
        "timeout": counts["timeout"],
        "error": counts["error"],
        "skipped": counts["skipped"],
        "planned": counts["planned"],
        "steps": steps,
    }


def _markdown(summary: dict[str, Any]) -> str:
    env = summary["environment"]
    lines = [
        "# Platoon 统一 e2e 验收套件报告",
        "",
        f"- 时间：{summary['started_at']} → {summary['finished_at']}",
        f"- 配置：`--profile {summary['profile']}`"
        + (f"，`--only {','.join(summary['only'])}`" if summary["only"] else "")
        + (f"，`--skip {','.join(summary['skip'])}`" if summary["skip"] else ""),
        f"- 分支：`{env['git_branch']}` @ `{env['git_head']}`",
        f"- 工作树：{'有未提交变更' if env.get('git_dirty') else '干净'}",
        f"- 环境：Python {env['python']}；{env['platform']}；{env['cpu_count']} 逻辑核",
        f"- 结论：**{'计划' if summary['dry_run'] else ('通过' if summary['ok'] else '失败')}**"
        f"（{summary['passed']} 通过 / {summary['failed']} 失败 / "
        f"{summary['timeout']} 超时 / {summary['error']} 错误 / "
        f"{summary['skipped']} 跳过 / {summary['planned']} 计划）",
        "",
        "## 套件结果",
        "",
        "| # | 套件 | 状态 | 耗时 s | 退出码 | 覆盖 |",
        "| --- | --- | --- | ---: | ---: | --- |",
    ]
    for index, step in enumerate(summary["steps"], start=1):
        exit_code = "—" if step["exit_code"] is None else str(step["exit_code"])
        evidence = step["evidence"].replace("|", "\\|")
        lines.append(
            f"| {index} | {step['id']} · {step['title']} | {step['status_label']} | "
            f"{step['duration_s']:.1f} | {exit_code} | {evidence} |"
        )

    lines.extend(["", "## 明细", ""])
    for step in summary["steps"]:
        lines.append(f"### {step['id']} · {step['title']}")
        lines.append("")
        lines.append(f"- 说明：{step['description']}")
        lines.append(f"- 状态：{step['status_label']}")
        lines.append(f"- 覆盖：{step['evidence']}")
        if step.get("report"):
            if summary["keep_reports"]:
                lines.append(f"- 子报告：`{step['report']}`")
            else:
                lines.append(f"- 子报告：`{Path(step['report']).name}`（临时目录，运行后清理）")
        lines.append(f"- 命令：`{shlex.join(step['command'])}`")
        lines.append("")

    failures = [step for step in summary["steps"] if step["status"] in FAILURE_STATUSES]
    if failures:
        lines.extend(["## 失败详情", ""])
        for step in failures:
            lines.extend(
                [
                    f"### {step['id']} · {step['title']}",
                    "",
                    f"命令：`{shlex.join(step['command'])}`",
                    "",
                    "```text",
                    step.get("output_tail", ""),
                    "```",
                    "",
                ]
            )

    lines.extend(
        [
            "## 复现",
            "",
            "```bash",
            "make e2e                 # 完整套件（journey + smoke + members + release）",
            "make e2e-quick           # 快速套件（smoke + members）",
            "python scripts/e2e_suite.py --profile full --json",
            "python scripts/e2e_suite.py --only smoke,members --report /tmp/e2e.md",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def _print_human(summary: dict[str, Any], report: Path | None) -> None:
    print("")
    print(f"统一 e2e 套件 · profile={summary['profile']} · {summary['total']} 个子套件")
    for index, step in enumerate(summary["steps"], start=1):
        exit_code = "—" if step["exit_code"] is None else str(step["exit_code"])
        print(
            f"{index:>2}. {step['id']:<8} {step['status_label']:<2} "
            f"{step['duration_s']:>6.1f}s  退出码 {exit_code:<4} {step['title']}  {step['evidence']}"
        )
    print("")
    print(f"结论：{'计划' if summary['dry_run'] else ('通过' if summary['ok'] else '失败')}")
    print(
        f"子套件：{summary['passed']} 通过 / {summary['failed']} 失败 / "
        f"{summary['timeout']} 超时 / {summary['error']} 错误 / "
        f"{summary['skipped']} 跳过 / {summary['planned']} 计划"
    )
    if report is not None:
        print(f"报告：{report}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="统一运行 P48/P49 的 e2e 验收脚本（journey / smoke / members / release）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--profile",
        choices=tuple(PROFILES),
        default="full",
        help="步骤集合：quick / full，默认 full",
    )
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        metavar="ID[,ID...]",
        help=f"只跑指定步骤，可重复或逗号分隔；可用：{', '.join(FULL_STEPS)}",
    )
    parser.add_argument(
        "--skip",
        action="append",
        default=[],
        metavar="ID[,ID...]",
        help="跳过指定步骤，可重复或逗号分隔",
    )
    parser.add_argument("--python", default=sys.executable, help="执行验收脚本的解释器，默认当前解释器")
    parser.add_argument("--timeout", type=float, default=None, help="覆盖所有子套件的秒级超时")
    parser.add_argument("--fail-fast", action="store_true", help="首次失败后停止后续步骤")
    parser.add_argument(
        "--dry-run",
        "--list",
        action="store_true",
        dest="dry_run",
        help="只生成计划与命令，不执行任何子套件",
    )
    parser.add_argument(
        "--reports-dir",
        type=Path,
        help="保留子套件的 Markdown 报告到指定目录；默认使用临时目录并在运行后清理",
    )
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT, help="聚合 Markdown 报告路径")
    parser.add_argument("--json", action="store_true", help="向 stdout 输出机器可读摘要")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        plan = build_plan(profile=args.profile, only=args.only, skip=args.skip)
    except ValueError as exc:
        parser.error(str(exc))

    def progress(message: str) -> None:
        print(message, file=sys.stderr)

    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    environment = _environment()
    only_ids = _split_ids(args.only)
    skip_ids = _split_ids(args.skip)
    temp: tempfile.TemporaryDirectory[str] | None = None
    if args.reports_dir is not None:
        reports_dir = args.reports_dir.resolve()
        reports_dir.mkdir(parents=True, exist_ok=True)
        keep_reports = True
    else:
        temp = tempfile.TemporaryDirectory(prefix="platoon-e2e-suite-")
        reports_dir = Path(temp.name)
        keep_reports = False

    try:
        ctx = Context(python=args.python, report_dir=reports_dir, keep_reports=keep_reports)
        results = execute(
            plan,
            ctx,
            fail_fast=args.fail_fast,
            timeout=args.timeout,
            dry_run=args.dry_run,
            progress=progress,
        )
        finished_at = datetime.now(UTC).isoformat(timespec="seconds")
        summary = _summary(
            results,
            profile=args.profile,
            only=only_ids,
            skip=skip_ids,
            dry_run=args.dry_run,
            keep_reports=keep_reports,
            started_at=started_at,
            finished_at=finished_at,
            environment=environment,
        )
        report_path = args.report
        if args.dry_run and report_path == DEFAULT_REPORT:
            report_path = None
        if report_path is not None:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(_markdown(summary), encoding="utf-8")
            progress(f"报告：{report_path}")
    finally:
        if temp is not None:
            temp.cleanup()

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        _print_human(summary, report_path)
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
