"""热路径性能阈值断言：把基准观察线变成默认可执行的回归测试。

阈值来自同一台机器上的稳定中位数，并留出约 8–120 倍余量，用来捕获数量级退化
（例如调度器回到固定 5ms 轮询、快照缓存失效、解析器退化为多次扫描），而不是把
正常抖动判成失败。完整基准矩阵与跨版本比较仍由 ``tools/bench_gate.py`` 负责。
"""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from tests.bench import bench_decision, bench_e2e, bench_pipeline, bench_spec
from tests.bench.support import BenchmarkResult

REPO = Path(__file__).resolve().parents[2]
THRESHOLDS = Path(__file__).with_name("thresholds.json")
BUDGETS: list[dict[str, Any]] = json.loads(THRESHOLDS.read_text(encoding="utf-8"))["budgets"]


def _cli_cold_start(repeat: int = 5) -> BenchmarkResult:
    """测量 ``python -m platoon --version``，包含解释器启动与模块导入。"""
    env = {**os.environ, "PYTHONPATH": str(REPO / "src")}
    samples: list[float] = []
    for _ in range(repeat):
        started = time.perf_counter()
        subprocess.run(
            [sys.executable, "-m", "platoon", "--version"],
            cwd=REPO,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        samples.append((time.perf_counter() - started) * 1000)
    return BenchmarkResult(suite="cli", scenario="cold-start", samples_ms=samples)


@pytest.fixture(scope="module")
def measured() -> list[BenchmarkResult]:
    """跑一轮小规模但覆盖全部 suite 的基准，供所有阈值断言复用。"""
    return [
        *bench_spec.run(roles=(8, 50), repeat=4),
        *bench_decision.run(repeat=4),
        *bench_pipeline.run(repeat=4, snapshot_sizes=(100,)),
        *bench_e2e.bench_launch(roles=(1,), repeat=6),
        bench_e2e.bench_direct(repeat=8),
        bench_e2e.bench_pm(repeat=8),
        bench_e2e.bench_throughput(tasks=10, rounds=4),
        *bench_e2e.bench_stage_breakdown(repeat=8),
        _cli_cold_start(),
    ]


def _matches(row: BenchmarkResult, budget: dict[str, Any]) -> bool:
    if row.suite != budget["suite"] or row.scenario != budget["scenario"]:
        return False
    return all(row.params.get(name) == value for name, value in budget["params"].items())


def _median_ms(row: BenchmarkResult) -> float:
    """丢弃明显的首样本冷启动，只看稳定态，避免把一次性预热判成回归。"""
    samples = row.samples_ms
    if len(samples) >= 4 and samples[0] > 3 * statistics.median(samples[1:]):
        samples = samples[1:]
    return statistics.median(samples)


def _assert_within_budget(row: BenchmarkResult, budget: dict[str, Any]) -> None:
    median = _median_ms(row)
    ceiling = float(budget["max_median_ms"])
    assert median <= ceiling, (
        f"{row.suite}/{row.scenario}{row.params} 中位 {median:.4f}ms "
        f"超过回归阈值 {ceiling:.4f}ms（{median / ceiling:.1f}×）；{budget.get('reason', '')}"
    )


def _budget_id(budget: dict[str, Any]) -> str:
    params = ",".join(f"{name}={value}" for name, value in sorted(budget["params"].items()))
    return f"{budget['suite']}-{budget['scenario']}" + (f"[{params}]" if params else "")


@pytest.mark.parametrize("budget", BUDGETS, ids=_budget_id)
def test_hot_path_median_stays_within_budget(measured: list[BenchmarkResult], budget: dict[str, Any]) -> None:
    matches = [row for row in measured if _matches(row, budget)]
    assert len(matches) == 1, f"阈值 {_budget_id(budget)} 匹配到 {len(matches)} 个基准场景"
    _assert_within_budget(matches[0], budget)


def test_every_budget_targets_a_measured_scenario(measured: list[BenchmarkResult]) -> None:
    """阈值配置不能悄悄失效：每个 budget 都必须有且只有一个真实场景。"""
    assert len(BUDGETS) >= 12
    for budget in BUDGETS:
        matches = [row for row in measured if _matches(row, budget)]
        assert len(matches) == 1, f"{_budget_id(budget)} 匹配到 {len(matches)} 个场景"
        assert budget["max_median_ms"] > 0
        assert budget.get("reason")


def test_budget_assertion_rejects_an_over_budget_result() -> None:
    """证明断言本身会失败，而不是只打印数字。"""
    slow = BenchmarkResult(suite="demo", scenario="slow", samples_ms=[5.0, 5.0])
    budget = {"suite": "demo", "scenario": "slow", "params": {}, "max_median_ms": 1.0}

    with pytest.raises(AssertionError, match="超过回归阈值"):
        _assert_within_budget(slow, budget)


def test_only_clear_warmup_samples_are_ignored() -> None:
    warm = BenchmarkResult(suite="e2e", scenario="stage-total", samples_ms=[10.0, 1.0, 1.0, 1.0])
    steady = BenchmarkResult(suite="e2e", scenario="stage-total", samples_ms=[1.0, 2.0, 1.0, 2.0])

    assert _median_ms(warm) == 1.0
    assert _median_ms(steady) == 1.5
