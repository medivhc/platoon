#!/usr/bin/env python3
"""连续运行全套测试，找出失败、报错与结果不一致的用例。

用法::

    python tools/check_stability.py                 # 默认 20 次
    python tools/check_stability.py --runs 5
    python tools/check_stability.py --report stability.md
    python tools/check_stability.py --pytest-arg=-m --pytest-arg=mvp

每次运行都使用独立的 pytest 基目录、独立的 JUnit XML 和不同的
``PYTHONHASHSEED``，避免上一次运行的临时文件或哈希顺序影响结果；未显式设置
``PLATOON_PENDING`` 时按 CI 约定使用 ``xfail``。退出码：
0 = 全部运行一致且没有失败/报错；1 = 有不稳定用例、失败或异常退出；2 = 参数/执行错误。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RUNS = 20
DEFAULT_TIMEOUT_S = 300


@dataclass
class RunResult:
    index: int
    hash_seed: str
    returncode: int
    duration_s: float
    counts: Counter[str] = field(default_factory=Counter)
    cases: dict[str, str] = field(default_factory=dict)
    durations: dict[str, float] = field(default_factory=dict)
    case_messages: dict[str, str] = field(default_factory=dict)
    stdout: str = ""
    stderr: str = ""


def _element_message(element: ET.Element) -> str:
    """把 ``<failure>`` / ``<error>`` 的消息与正文合并成一段可读文本。"""
    parts = [element.get("message", "").strip(), (element.text or "").strip()]
    return "\n".join(part for part in parts if part)


def _parse_junit(path: Path, index: int, hash_seed: str, returncode: int) -> RunResult:
    root = ET.parse(path).getroot()
    suite = root.find("testsuite") if root.tag != "testsuite" else root
    duration = float(suite.get("time", "0")) if suite is not None else 0.0
    result = RunResult(index=index, hash_seed=hash_seed, returncode=returncode, duration_s=duration)
    for case in root.iter("testcase"):
        name = f"{case.get('classname', '')}::{case.get('name', '')}"
        failure = case.find("failure")
        error = case.find("error")
        if failure is not None:
            status = "failed"
            result.case_messages[name] = _element_message(failure)
        elif error is not None:
            status = "error"
            result.case_messages[name] = _element_message(error)
        elif case.find("skipped") is not None:
            skipped = case.find("skipped")
            kind = skipped.get("type", "") if skipped is not None else ""
            status = "xfailed" if "xfail" in kind else "skipped"
        else:
            status = "passed"
        result.cases[name] = status
        try:
            result.durations[name] = float(case.get("time", "0") or 0)
        except ValueError:
            result.durations[name] = 0.0
        result.counts[status] += 1
    return result


def _run_env(index: int, base: Mapping[str, str] | None = None) -> dict[str, str]:
    """构造单次运行的子进程环境。

    每次运行使用不同的 ``PYTHONHASHSEED``，避免哈希顺序掩盖顺序依赖；未显式设置
    ``PLATOON_PENDING`` 时沿用 CI 约定 ``xfail``，但调用方显式覆盖时保持原值。
    """
    env = dict(os.environ if base is None else base)
    env["PYTHONHASHSEED"] = str(index)
    env.setdefault("PLATOON_PENDING", "xfail")
    return env


def _run_once(
    *,
    python: str,
    index: int,
    base_temp: Path,
    pytest_args: list[str],
    timeout_s: int,
) -> RunResult:
    run_dir = base_temp / f"run-{index:02d}"
    run_dir.mkdir(parents=True)
    junit = run_dir / "report.xml"
    env = _run_env(index)
    hash_seed = env["PYTHONHASHSEED"]
    command = [
        python,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        f"--basetemp={run_dir / 'pytest-tmp'}",
        f"--junitxml={junit}",
        *pytest_args,
    ]
    completed = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        timeout=timeout_s,
        check=False,
    )
    if not junit.exists():
        result = RunResult(
            index=index,
            hash_seed=hash_seed,
            returncode=completed.returncode,
            duration_s=0.0,
        )
        result.stdout = completed.stdout
        result.stderr = completed.stderr
        return result
    result = _parse_junit(junit, index, hash_seed, completed.returncode)
    result.stdout = completed.stdout
    result.stderr = completed.stderr
    return result


def _format_counts(counts: Counter[str]) -> str:
    order = ("passed", "xfailed", "skipped", "failed", "error")
    return ", ".join(f"{key} {counts.get(key, 0)}" for key in order if counts.get(key, 0))


def _analyse(runs: list[RunResult]) -> tuple[list[str], list[str], list[str]]:
    """返回（失败用例，不稳定用例，缺失用例）。"""
    every_case = sorted({case for run in runs for case in run.cases})
    failed: list[str] = []
    inconsistent: list[str] = []
    missing: list[str] = []
    for case in every_case:
        outcomes = [run.cases.get(case) for run in runs]
        if any(outcome in ("failed", "error") for outcome in outcomes):
            failed.append(case)
        if None in outcomes:
            missing.append(case)
        elif len(set(outcomes)) > 1:
            inconsistent.append(case)
    return failed, inconsistent, missing


def _bad_exits(runs: list[RunResult]) -> list[int]:
    """返回“进程非零退出，但 JUnit 中没有 failure/error”的运行编号。

    这类问题通常来自 pytest 自身错误、插件异常或测试收集失败；只看用例状态会
    把它们误判成通过。
    """
    return [
        run.index
        for run in runs
        if run.returncode != 0 and not any(status in ("failed", "error") for status in run.cases.values())
    ]


def _slowest_cases(runs: list[RunResult], limit: int = 10) -> list[tuple[float, str]]:
    """按各轮最大值返回最慢的用例，帮助评估等待超时余量。"""
    worst: dict[str, float] = {}
    for run in runs:
        for case, duration in run.durations.items():
            worst[case] = max(worst.get(case, 0.0), duration)
    return sorted(((duration, case) for case, duration in worst.items()), reverse=True)[:limit]


def _failing_runs(runs: list[RunResult]) -> list[RunResult]:
    """返回有失败用例或非零退出的运行，用于提取证据。"""
    return [
        run
        for run in runs
        if run.returncode != 0 or any(status in ("failed", "error") for status in run.cases.values())
    ]


def _run_excerpt(run: RunResult, limit: int = 4000) -> str:
    """合并一次运行的 stdout/stderr 尾部，便于在报告里直接看到失败原因。"""
    output = "\n".join(part for part in (run.stdout.strip(), run.stderr.strip()) if part)
    return output[-limit:]


def _git_revision() -> str:
    """返回当前代码版本；git 不可用时返回 unknown，不影响报告生成。"""
    try:
        revision = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        dirty = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
    except OSError:
        return "unknown"
    if revision.returncode != 0 or not revision.stdout.strip():
        return "unknown"
    suffix = "（有未提交改动）" if dirty.returncode == 0 and dirty.stdout.strip() else ""
    return revision.stdout.strip() + suffix


def _pending_mode() -> str:
    return os.environ.get("PLATOON_PENDING") or "xfail（默认）"


def _write_report(
    path: Path,
    *,
    runs: list[RunResult],
    failed: list[str],
    inconsistent: list[str],
    missing: list[str],
    command: str,
    total_duration: float,
) -> None:
    bad_exits = _bad_exits(runs)
    lines = [
        "# 测试稳定性报告",
        "",
        f"- 生成时间：{datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"- 代码版本：`{_git_revision()}`",
        f"- 平台：`{sys.platform}`",
        f"- Python：`{sys.version.split()[0]}`",
        f"- PLATOON_PENDING：`{_pending_mode()}`",
        f"- 时间缩放：`{os.environ.get('PLATOON_TEST_TIME_SCALE') or '1.0'}`",
        f"- 命令：`{command}`",
        f"- 运行次数：{len(runs)}",
        f"- 总耗时：{total_duration:.1f}s",
        "",
        "## 结论",
        "",
    ]
    if failed or inconsistent or missing or bad_exits:
        lines.append("发现需要处理的问题。")
    else:
        lines.append("全部运行结果一致，没有失败、报错或不稳定用例。")
    lines += [
        "",
        "## 每次运行",
        "",
        "| 运行 | PYTHONHASHSEED | 结果 | 用例统计 | 耗时 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for run in runs:
        status = "通过" if run.returncode == 0 else f"退出码 {run.returncode}"
        lines.append(
            f"| {run.index:02d} | {run.hash_seed} | {status} | "
            f"{_format_counts(run.counts)} | {run.duration_s:.2f}s |"
        )
    slowest = _slowest_cases(runs)
    if slowest:
        lines += [
            "",
            "## 最慢用例",
            "",
            "| 用例 | 各轮最大耗时 |",
            "| --- | ---: |",
        ]
        lines += [f"| `{case}` | {duration:.3f}s |" for duration, case in slowest]
    for title, items in (
        ("失败或报错", failed),
        ("结果不一致", inconsistent),
        ("部分运行缺失", missing),
        ("非零退出但 JUnit 未体现失败", [f"第 {index:02d} 次" for index in bad_exits]),
    ):
        lines += ["", f"## {title}", ""]
        if items:
            lines += [f"- `{item}`" for item in items]
        else:
            lines.append("无。")
    lines += ["", "## 失败详情", ""]
    details: dict[str, str] = {}
    for run in runs:
        for case, message in run.case_messages.items():
            details.setdefault(case, message)
    if details:
        for case, message in details.items():
            lines += [f"### `{case}`", "", "```text", message.strip()[:4000], "```", ""]
    else:
        lines.append("无。")
    failures = _failing_runs(runs)
    if failures:
        lines += ["", "## 失败运行输出（尾部）", ""]
        for run in failures:
            excerpt = _run_excerpt(run) or "（没有捕获到输出）"
            lines += [
                f"### 第 {run.index:02d} 次（退出码 {run.returncode}）",
                "",
                "```text",
                excerpt,
                "```",
                "",
            ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS, help=f"运行次数（默认 {DEFAULT_RUNS}）")
    parser.add_argument("--python", default=sys.executable, help="用于运行 pytest 的解释器")
    parser.add_argument("--report", type=Path, help="把 Markdown 报告写到这个路径")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_S, help="单次运行超时秒数")
    parser.add_argument("--pytest-arg", action="append", default=[], help="追加给 pytest 的参数，可重复")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs 必须大于 0")
    if args.timeout < 1:
        parser.error("--timeout 必须大于 0")

    runs: list[RunResult] = []
    started = datetime.now()
    with tempfile.TemporaryDirectory(prefix="platoon-stability-") as temp:
        base_temp = Path(temp)
        for index in range(1, args.runs + 1):
            try:
                run = _run_once(
                    python=args.python,
                    index=index,
                    base_temp=base_temp,
                    pytest_args=args.pytest_arg,
                    timeout_s=args.timeout,
                )
            except subprocess.TimeoutExpired:
                print(f"第 {index} 次运行超过 {args.timeout}s，终止。", file=sys.stderr)
                return 2
            runs.append(run)
            status = "ok" if run.returncode == 0 else f"rc={run.returncode}"
            print(f"[{index:02d}/{args.runs}] {status}  {_format_counts(run.counts)}  {run.duration_s:.2f}s")
            if run.returncode != 0 and not run.counts:
                print(run.stdout[-4000:], file=sys.stdout)
                print(run.stderr[-4000:], file=sys.stderr)
                break

    total_duration = (datetime.now() - started).total_seconds()
    failed, inconsistent, missing = _analyse(runs)
    bad_exits = _bad_exits(runs)
    print()
    if failed or inconsistent or missing or bad_exits:
        print("发现问题：", file=sys.stderr)
        for title, items in (
            ("失败", failed),
            ("不一致", inconsistent),
            ("缺失", missing),
            ("JUnit 未体现的非零退出", [f"第 {index:02d} 次" for index in bad_exits]),
        ):
            for item in items:
                print(f"  {title}: {item}", file=sys.stderr)
    else:
        print(f"{len(runs)} 次运行结果一致，没有失败或不稳定用例。")

    if args.report is not None:
        command = " ".join([Path(args.python).name, "-m", "pytest", "-q", *args.pytest_arg])
        _write_report(
            args.report,
            runs=runs,
            failed=failed,
            inconsistent=inconsistent,
            missing=missing,
            command=command,
            total_duration=total_duration,
        )
        print(f"报告：{args.report}")

    ok = len(runs) == args.runs and not failed and not inconsistent and not missing and not bad_exits
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
