#!/usr/bin/env python3
"""一键发布演练：按发布清单顺序执行全部门槛并输出可复核报告。

用法::

    python scripts/rehearse_release.py
    python scripts/rehearse_release.py --profile quick
    python scripts/rehearse_release.py --only version,trace --json
    python scripts/rehearse_release.py --skip e2e --report /tmp/opencode/w80-rehearsal.md

脚本只编排仓库已有的发布命令，不复制其内部逻辑。默认 ``full`` 配置按以下顺序执行：
版本一致性 → 可追溯性 → lint → 格式 → 类型 → 全量测试 → 构建 → 干净 venv 安装 →
源码 smoke → 一键安装 smoke → 端到端发布验收。任何步骤失败返回 1；``--dry-run`` 只打印计划。
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shlex
import shutil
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

QUICK_STEPS = ("version", "trace", "lint", "format", "types", "tests")
STANDARD_STEPS = (*QUICK_STEPS, "build", "artifact", "wheel")
FULL_STEPS = (*STANDARD_STEPS, "smoke", "install", "e2e")
PROFILES: dict[str, tuple[str, ...]] = {
    "quick": QUICK_STEPS,
    "standard": STANDARD_STEPS,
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
    """一次演练的执行上下文。"""

    python: str
    workdir: Path


@dataclass(frozen=True)
class Step:
    """发布清单中的一步。"""

    id: str
    title: str
    description: str
    command: Callable[[Context], list[str]]
    timeout: int = 900
    posix_only: bool = False
    requires: tuple[str, ...] = ()


@dataclass
class StepResult:
    """一步的实际执行结果。"""

    step: Step
    command: list[str]
    status: str
    exit_code: int | None = None
    duration_s: float = 0.0
    output_tail: str = ""


def _steps() -> dict[str, Step]:
    """返回发布清单的完整步骤表；顺序由模块级元组控制。"""
    return {
        "version": Step(
            id="version",
            title="版本一致性",
            description="pyproject / 包版本 / CHANGELOG 三处一致",
            command=lambda ctx: [ctx.python, "tools/check_version.py"],
            timeout=120,
        ),
        "trace": Step(
            id="trace",
            title="可追溯性",
            description="每个 MVP 功能点都有测试覆盖",
            command=lambda ctx: [ctx.python, "tools/check_trace.py"],
            timeout=120,
        ),
        "lint": Step(
            id="lint",
            title="Lint",
            description="ruff check .",
            command=lambda ctx: [ctx.python, "-m", "ruff", "check", "."],
            timeout=300,
        ),
        "format": Step(
            id="format",
            title="格式",
            description="ruff format --check .",
            command=lambda ctx: [ctx.python, "-m", "ruff", "format", "--check", "."],
            timeout=300,
        ),
        "types": Step(
            id="types",
            title="类型检查",
            description="mypy",
            command=lambda ctx: [ctx.python, "-m", "mypy"],
            timeout=300,
        ),
        "tests": Step(
            id="tests",
            title="全量测试",
            description="pytest -q，不设置 PLATOON_PENDING",
            command=lambda ctx: [ctx.python, "-m", "pytest", "-q"],
            timeout=1800,
        ),
        "build": Step(
            id="build",
            title="构建产物",
            description="python -m build，生成 sdist 与 wheel",
            command=lambda ctx: [ctx.python, "-m", "build"],
            timeout=600,
        ),
        "artifact": Step(
            id="artifact",
            title="sdist 校验",
            description="检查 tarball 完整性、顶层布局与四处版本一致性",
            command=lambda ctx: [
                ctx.python,
                "scripts/verify_artifact.py",
                "--dist",
                "dist",
                "--json",
            ],
            timeout=120,
        ),
        "wheel": Step(
            id="wheel",
            title="干净 venv 安装",
            description="从 wheel 安装并跑通入口、运行与回放",
            command=lambda ctx: [
                ctx.python,
                "scripts/verify_release.py",
                "--dist",
                "dist",
                "--json",
            ],
            timeout=600,
        ),
        "smoke": Step(
            id="smoke",
            title="源码 smoke",
            description="源码模式下跑通 init → turn → task → replay",
            command=lambda ctx: [ctx.python, "scripts/smoke_e2e.py", "--source", "--json"],
            timeout=600,
        ),
        "install": Step(
            id="install",
            title="一键安装 smoke",
            description="install.sh 创建临时 venv、安装并跑通用户旅程",
            command=lambda ctx: [
                "bash",
                "install.sh",
                "--venv",
                str(ctx.workdir / "install-venv"),
                "--python",
                ctx.python,
                "--json",
            ],
            timeout=900,
            posix_only=True,
            requires=("bash",),
        ),
        "e2e": Step(
            id="e2e",
            title="端到端发布验收",
            description="录制、回放、错误恢复与运行期恢复",
            command=lambda ctx: [
                ctx.python,
                "scripts/e2e_release.py",
                "--report",
                str(ctx.workdir / "e2e-release.md"),
                "--json",
            ],
            timeout=1800,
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
    """按 profile / only / skip 生成有序步骤列表。

    ``--only`` 从完整清单中选择，忽略 profile；``--skip`` 最后移除。未知 ID 直接报错，
    避免拼写错误被静默忽略。
    """
    specs = _steps()
    only_ids = _split_ids(only)
    skip_ids = _split_ids(skip)
    unknown = (set(only_ids) | set(skip_ids)) - set(specs)
    if unknown:
        raise ValueError(f"未知步骤：{', '.join(sorted(unknown))}；可用步骤：{', '.join(FULL_STEPS)}")
    selected = list(only_ids) if only_ids else list(PROFILES[profile])
    selected_set = set(selected)
    skip_set = set(skip_ids)
    selected = [step_id for step_id in FULL_STEPS if step_id in selected_set and step_id not in skip_set]
    if not selected:
        raise ValueError("筛选后没有可执行的步骤")
    return [specs[step_id] for step_id in selected]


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
    """演练必须比 CI 更严格：移除 PLATOON_PENDING，避免未实现用例被记成 xfail。"""
    env = os.environ.copy()
    env.pop("PLATOON_PENDING", None)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _preflight(step: Step) -> tuple[str, str] | None:
    """返回 ``(status, reason)``：平台不适用记为跳过，缺少依赖记为启动错误。"""
    if step.posix_only and os.name == "nt":
        return "skipped", "仅 POSIX 平台执行"
    missing = [executable for executable in step.requires if shutil.which(executable) is None]
    if missing:
        return "error", f"缺少必需的可执行文件：{', '.join(missing)}"
    return None


def _command_for(step: Step, ctx: Context) -> tuple[list[str], str | None]:
    """构造步骤命令；构造本身失败时返回空命令与可复核的错误说明。"""
    try:
        return step.command(ctx), None
    except Exception as exc:
        # 启动错误必须转成结果，不能中断整场演练。
        return [], f"启动命令失败：{type(exc).__name__}: {exc}"


def _kill_process_group(process: subprocess.Popen[str]) -> None:
    """超时后终止整个子进程组，避免 pip / pytest 等孙进程继续运行。"""
    if os.name == "nt":
        process.kill()
        return
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except OSError:
        process.kill()


def _run_step(
    step: Step,
    ctx: Context,
    *,
    timeout: float | None = None,
    progress: Callable[[str], None] | None = None,
) -> StepResult:
    """执行一步；超时、启动失败与普通失败都转换成结果，不抛异常。"""
    started = time.perf_counter()
    command, command_error = _command_for(step, ctx)
    if command_error is not None:
        if progress is not None:
            progress(f"错误：{command_error}")
        return StepResult(
            step=step,
            command=command,
            status="error",
            duration_s=round(time.perf_counter() - started, 3),
            output_tail=_tail(command_error),
        )

    preflight = _preflight(step)
    if preflight is not None:
        status, reason = preflight
        if progress is not None:
            progress(f"{'错误' if status == 'error' else '跳过'}：{reason}")
        return StepResult(step=step, command=command, status=status, output_tail=reason)

    limit = timeout if timeout is not None else step.timeout
    if progress is not None:
        progress(f"$ {shlex.join(command)}")
    popen_kwargs: dict[str, Any] = {}
    if os.name != "nt":
        # 独立的会话/进程组让超时可以连同孙进程一起终止。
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
        duration = time.perf_counter() - started
        return StepResult(
            step=step,
            command=command,
            status="error",
            duration_s=round(duration, 3),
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
    return StepResult(
        step=step,
        command=command,
        status="passed" if process.returncode == 0 else "failed",
        exit_code=process.returncode,
        duration_s=round(duration, 3),
        output_tail=_tail(output),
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
        result = _run_step(step, ctx, timeout=timeout, progress=progress)
        results.append(result)
        if progress is not None:
            label = STATUS_LABELS[result.status]
            progress(f"    {label} ({result.duration_s:.1f}s)")
        if fail_fast and result.status in FAILURE_STATUSES:
            stopped = True
    return results


def _summary(
    results: Sequence[StepResult],
    *,
    profile: str,
    only: Sequence[str],
    skip: Sequence[str],
    dry_run: bool,
    started_at: str,
    finished_at: str,
    environment: dict[str, Any],
    workdir: Path,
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
        "started_at": started_at,
        "finished_at": finished_at,
        "workdir": str(workdir),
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
        "# Platoon 发布演练报告",
        "",
        f"- 时间：{summary['started_at']} → {summary['finished_at']}",
        f"- 配置：`--profile {summary['profile']}`"
        + (f"，`--only {','.join(summary['only'])}`" if summary["only"] else "")
        + (f"，`--skip {','.join(summary['skip'])}`" if summary["skip"] else ""),
        f"- 分支：`{env['git_branch']}` @ `{env['git_head']}`",
        f"- 工作树：{'有未提交变更' if env.get('git_dirty') else '干净'}",
        f"- 环境：Python {env['python']}；{env['platform']}；{env['cpu_count']} 逻辑核",
        f"- 工作目录：`{summary['workdir']}`",
        f"- 结论：**{'通过' if summary['ok'] else '失败'}**"
        f"（{summary['passed']} 通过 / {summary['failed']} 失败 / "
        f"{summary['timeout']} 超时 / {summary['error']} 错误 / "
        f"{summary['skipped']} 跳过 / {summary['planned']} 计划）",
        "",
        "## 步骤",
        "",
        "| # | 步骤 | 状态 | 耗时 s | 退出码 | 命令 |",
        "| --- | --- | --- | ---: | ---: | --- |",
    ]
    for index, step in enumerate(summary["steps"], start=1):
        exit_code = "—" if step["exit_code"] is None else str(step["exit_code"])
        command = shlex.join(step["command"]).replace("|", "\\|")
        lines.append(
            f"| {index} | {step['id']} · {step['title']} | {step['status_label']} | "
            f"{step['duration_s']:.1f} | {exit_code} | `{command}` |"
        )

    failures = [step for step in summary["steps"] if step["status"] in FAILURE_STATUSES]
    if failures:
        lines.extend(["", "## 失败详情", ""])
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
            "",
            "## 复现",
            "",
            "```bash",
            "python scripts/rehearse_release.py --report /tmp/opencode/w80-rehearsal.md",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def _print_human(summary: dict[str, Any], report: Path | None) -> None:
    print("")
    print(f"发布演练 · profile={summary['profile']} · {summary['total']} 个步骤")
    for index, step in enumerate(summary["steps"], start=1):
        exit_code = "—" if step["exit_code"] is None else str(step["exit_code"])
        print(
            f"{index:>2}. {step['id']:<8} {step['status_label']:<2} "
            f"{step['duration_s']:>6.1f}s  退出码 {exit_code:<4} {step['title']}"
        )
    print("")
    print(f"结论：{'通过' if summary['ok'] else '失败'}")
    print(
        f"步骤：{summary['passed']} 通过 / {summary['failed']} 失败 / "
        f"{summary['timeout']} 超时 / {summary['error']} 错误 / "
        f"{summary['skipped']} 跳过 / {summary['planned']} 计划"
    )
    if report is not None:
        print(f"报告：{report}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="按发布清单顺序执行版本、质量、构建、安装与端到端验收",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--profile",
        choices=tuple(PROFILES),
        default="full",
        help="步骤集合：quick / standard / full，默认 full",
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
    parser.add_argument("--python", default=sys.executable, help="执行门槛的解释器，默认当前解释器")
    parser.add_argument("--timeout", type=float, default=None, help="覆盖所有步骤的秒级超时")
    parser.add_argument("--fail-fast", action="store_true", help="首次失败后停止后续步骤")
    parser.add_argument(
        "--dry-run",
        "--list",
        action="store_true",
        dest="dry_run",
        help="只生成计划与命令，不执行任何步骤",
    )
    parser.add_argument("--json", action="store_true", help="向 stdout 输出机器可读摘要")
    parser.add_argument("--report", type=Path, help="把 Markdown 演练报告写到指定路径")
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
    with tempfile.TemporaryDirectory(prefix="platoon-rehearsal-") as tmp:
        ctx = Context(python=args.python, workdir=Path(tmp))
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
            started_at=started_at,
            finished_at=finished_at,
            environment=environment,
            workdir=ctx.workdir,
        )
        if args.report is not None:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(_markdown(summary), encoding="utf-8")
            progress(f"报告：{args.report}")

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        _print_human(summary, args.report)
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
