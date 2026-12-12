"""计时、统计与报告：所有基准场景共用。

约定：

- 每个样本是一次（或一批）操作的总耗时，换算成**单次操作毫秒**后保存；
- 吞吐由平均单次耗时换算成 ``ops/s``，便于横向比较；
- 端到端场景可以额外记录 ``tasks/s``，但底层仍是墙钟时间；
- 结果只用于同一台机器上的回归观察，不作跨机器承诺。
"""

from __future__ import annotations

import json
import math
import os
import platform
import statistics
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]


@dataclass
class BenchmarkResult:
    """一个场景的测量结果。"""

    suite: str
    scenario: str
    samples_ms: list[float]
    params: dict[str, Any] = field(default_factory=dict)
    # 每个样本内部实际执行的操作数；用于解释为什么某些场景使用批测量。
    number: int = 1

    def summary(self) -> dict[str, Any]:
        samples = sorted(self.samples_ms)
        mean = statistics.fmean(samples)
        return {
            "suite": self.suite,
            "scenario": self.scenario,
            "params": dict(self.params),
            "number": self.number,
            "n": len(samples),
            "min_ms": round(samples[0], 4),
            "median_ms": round(statistics.median(samples), 4),
            "mean_ms": round(mean, 4),
            "p95_ms": round(_percentile(samples, 0.95), 4),
            "max_ms": round(samples[-1], 4),
            "stdev_ms": round(statistics.pstdev(samples), 4) if len(samples) > 1 else 0.0,
            "ops_per_s": round(1000.0 / mean, 2) if mean > 0 else math.inf,
        }

    def as_dict(self) -> dict[str, Any]:
        return {**self.summary(), "samples_ms": [round(value, 6) for value in self.samples_ms]}


def measure(
    fn: Callable[[], Any],
    *,
    repeat: int,
    number: int = 1,
    warmup: int = 1,
) -> list[float]:
    """执行 ``repeat`` 个样本，每个样本连续调用 ``fn`` ``number`` 次。"""
    if repeat <= 0:
        raise ValueError("repeat 必须为正整数")
    if number <= 0:
        raise ValueError("number 必须为正整数")
    for _ in range(max(0, warmup)):
        for _ in range(number):
            fn()

    samples: list[float] = []
    for _ in range(repeat):
        started = time.perf_counter_ns()
        for _ in range(number):
            fn()
        elapsed_ns = time.perf_counter_ns() - started
        samples.append(elapsed_ns / 1_000_000 / number)
    return samples


def measure_prepared(
    prepare: Callable[[int], Callable[[], None]],
    *,
    repeat: int,
    number: int,
    ops_per_sample: int | None = None,
) -> list[float]:
    """测量"先准备、再批量执行"的场景。

    ``prepare(n)`` 在计时区间之外构造夹具，并返回一次性执行若干操作的函数。
    默认把耗时除以 ``n``；当夹具规模与操作数不同（例如发布一次包含 n 条任务的
    快照、导出一次包含 n 条消息的录制）时，用 ``ops_per_sample`` 显式指定除数。
    这样任务创建、对象装配等准备工作不会混进被测阶段。
    """
    if repeat <= 0 or number <= 0:
        raise ValueError("repeat 与 number 必须为正整数")
    operations = number if ops_per_sample is None else ops_per_sample
    if operations <= 0:
        raise ValueError("ops_per_sample 必须为正整数")
    for _ in range(max(0, min(2, repeat // 5))):
        prepare(number)()

    samples: list[float] = []
    for _ in range(repeat):
        operation = prepare(number)
        started = time.perf_counter_ns()
        operation()
        elapsed_ns = time.perf_counter_ns() - started
        samples.append(elapsed_ns / 1_000_000 / operations)
    return samples


def result(
    suite: str,
    scenario: str,
    samples_ms: Sequence[float],
    *,
    params: dict[str, Any] | None = None,
    number: int = 1,
) -> BenchmarkResult:
    if not samples_ms:
        raise ValueError("样本不能为空")
    return BenchmarkResult(
        suite=suite,
        scenario=scenario,
        samples_ms=[float(value) for value in samples_ms],
        params=params or {},
        number=number,
    )


def environment() -> dict[str, Any]:
    """记录足以解释数字来源的环境信息。"""
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": _cpu_model() or platform.processor() or "unknown",
        "cpu_count": os.cpu_count(),
        "repo": str(REPO),
        "git_head": _git_head(),
        "git_branch": _git_branch(),
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


def format_environment(env: dict[str, Any]) -> str:
    return (
        f"Python {env['python']} ({env['implementation']}) · {env['platform']} · "
        f"{env['cpu_count']} logical CPUs · HEAD {env['git_head']}"
    )


def format_markdown(results: Iterable[BenchmarkResult], env: dict[str, Any]) -> str:
    """输出可直接贴进文档的 Markdown。"""
    rows = list(results)
    lines = [
        "## 环境",
        "",
        "| 项 | 值 |",
        "| --- | --- |",
        f"| Python | {env['python']} ({env['implementation']}) |",
        f"| 平台 | {env['platform']} |",
        f"| CPU | {env['processor']}（{env['cpu_count']} 逻辑核） |",
        f"| 测量提交 | `{env['git_head']}`（`{env['git_branch']}`） |",
        f"| 测量时间 | {env['measured_at']} |",
        "| 计时方式 | `time.perf_counter_ns()`，单进程墙钟时间 |",
        "",
    ]

    suites: dict[str, list[BenchmarkResult]] = {}
    for row in rows:
        suites.setdefault(row.suite, []).append(row)

    titles = {
        "spec": "spec 加载",
        "decision": "决策链路",
        "pipeline": "pipeline 各阶段",
        "e2e": "端到端与吞吐",
    }
    for suite, suite_rows in suites.items():
        lines.extend(
            [
                f"### {titles.get(suite, suite)}",
                "",
                "| 场景 | 参数 | n | 中位 ms | p95 ms | min ms | max ms | ops/s |",
                "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for row in suite_rows:
            summary = row.summary()
            lines.append(
                "| {scenario} | {params} | {n} | {median_ms} | {p95_ms} | {min_ms} | "
                "{max_ms} | {ops_per_s} |".format(
                    scenario=summary["scenario"],
                    params=_format_params(summary["params"]),
                    n=summary["n"],
                    median_ms=_fmt(summary["median_ms"]),
                    p95_ms=_fmt(summary["p95_ms"]),
                    min_ms=_fmt(summary["min_ms"]),
                    max_ms=_fmt(summary["max_ms"]),
                    ops_per_s=_fmt(summary["ops_per_s"], 2),
                )
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def format_json(results: Iterable[BenchmarkResult], env: dict[str, Any]) -> str:
    payload = {"environment": env, "results": [row.as_dict() for row in results]}
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


def _percentile(ordered: list[float], ratio: float) -> float:
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * ratio
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _format_params(params: dict[str, Any]) -> str:
    if not params:
        return "—"
    return ", ".join(f"{key}={value}" for key, value in params.items())


def _fmt(value: Any, digits: int = 4) -> str:
    if isinstance(value, float):
        if math.isinf(value):
            return "∞"
        return f"{value:.{digits}f}"
    return str(value)


def _cpu_model() -> str | None:
    try:
        text = Path("/proc/cpuinfo").read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        if line.lower().startswith("model name"):
            _, _, value = line.partition(":")
            value = value.strip()
            if value:
                return value
    return None


def _git_head() -> str:
    return _git(["rev-parse", "--short", "HEAD"])


def _git_branch() -> str:
    return _git(["rev-parse", "--abbrev-ref", "HEAD"])


def _git(args: list[str]) -> str:
    try:
        completed = subprocess.run(
            ["git", "-C", str(REPO), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return "unknown"
    return completed.stdout.strip() or "unknown"


def ensure_src_on_path() -> None:
    """允许直接执行 ``python tests/bench/...`` 时导入 ``src/platoon``。"""
    src = str(REPO / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
