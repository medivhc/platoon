"""热路径性能阈值断言：把基准观察线变成默认可执行的回归测试。

阈值来自同一台机器上的稳定中位数，并留出约 8–120 倍余量，用来捕获数量级退化
（例如调度器回到固定 5ms 轮询、快照缓存失效、解析器退化为多次扫描），而不是把
正常抖动判成失败。完整基准矩阵与跨版本比较仍由 ``tools/bench_gate.py`` 负责。
"""

from __future__ import annotations

import json
import math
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
    """按 suite + scenario + 预算声明的参数匹配；基准可额外记录描述性参数。"""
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


def _budget_key(budget: dict[str, Any]) -> tuple[str, str, str]:
    """把 suite/scenario/params 归一化成可比较的键，用于发现重复阈值。"""
    params = json.dumps(budget["params"], sort_keys=True, ensure_ascii=False)
    return str(budget["suite"]), str(budget["scenario"]), params


def _validate_budgets(budgets: list[dict[str, Any]]) -> None:
    """阈值配置的边界校验：有限正数、有原因、同一场景只允许一条。"""
    seen: set[tuple[str, str, str]] = set()
    for budget in budgets:
        ceiling = float(budget["max_median_ms"])
        assert math.isfinite(ceiling), f"阈值 {_budget_id(budget)} 必须为有限数，实际 {ceiling}"
        assert ceiling > 0, f"阈值 {_budget_id(budget)} 必须为正数，实际 {ceiling}"
        assert budget.get("reason"), f"阈值 {_budget_id(budget)} 缺少 reason"
        key = _budget_key(budget)
        assert key not in seen, f"阈值 {_budget_id(budget)} 重复定义"
        seen.add(key)


# P61 §10 发布后基准刷新中的关键用户路径中位数（毫秒）。这里把它作为
# “已发布观察线”与 P62 阈值做整合校验：阈值可以比观察线宽松，但不能低于
# 已记录基线，否则守卫会在正常机器上误报，或掩盖场景改名后失效。
P61_ACCEPTANCE_BASELINES: tuple[tuple[str, str, dict[str, Any], float], ...] = (
    ("spec", "load", {"roles": 50}, 7.574),
    ("decision", "build-messages", {"context": "large"}, 0.0181),
    ("decision", "decide", {"outcome": "valid"}, 0.0016),
    ("pipeline", "action-delegate", {}, 0.0093),
    ("pipeline", "scheduler-call", {}, 0.0153),
    ("e2e", "launch", {"roles": 1}, 2.203),
    ("e2e", "task-direct", {"path": "human->w1"}, 0.227),
    ("e2e", "task-pm", {"path": "human->pm->w1->pm"}, 0.383),
    ("e2e", "task-throughput", {"tasks_per_round": 10, "rounds": 4}, 0.273),
)


@pytest.mark.parametrize("budget", BUDGETS, ids=_budget_id)
def test_hot_path_median_stays_within_budget(measured: list[BenchmarkResult], budget: dict[str, Any]) -> None:
    matches = [row for row in measured if _matches(row, budget)]
    assert len(matches) == 1, f"阈值 {_budget_id(budget)} 匹配到 {len(matches)} 个基准场景"
    _assert_within_budget(matches[0], budget)


def test_every_budget_targets_a_measured_scenario(measured: list[BenchmarkResult]) -> None:
    """阈值配置不能悄悄失效：每个 budget 都必须有且只有一个真实场景。"""
    assert len(BUDGETS) >= 12
    _validate_budgets(BUDGETS)
    for budget in BUDGETS:
        matches = [row for row in measured if _matches(row, budget)]
        assert len(matches) == 1, f"{_budget_id(budget)} 匹配到 {len(matches)} 个场景"


def test_budget_assertion_rejects_an_over_budget_result() -> None:
    """证明断言本身会失败，而不是只打印数字。"""
    slow = BenchmarkResult(suite="demo", scenario="slow", samples_ms=[5.0, 5.0])
    budget = {"suite": "demo", "scenario": "slow", "params": {}, "max_median_ms": 1.0}

    with pytest.raises(AssertionError, match="超过回归阈值"):
        _assert_within_budget(slow, budget)


def test_budget_ceiling_accepts_the_exact_limit_and_rejects_the_next_step() -> None:
    """阈值边界是闭区间：恰好等于上限通过，略微超过必须失败。"""
    budget = {"suite": "demo", "scenario": "edge", "params": {}, "max_median_ms": 1.0}
    exact = BenchmarkResult(suite="demo", scenario="edge", samples_ms=[1.0, 1.0])
    over = BenchmarkResult(suite="demo", scenario="edge", samples_ms=[1.0, 1.0 + 1e-6])

    _assert_within_budget(exact, budget)
    with pytest.raises(AssertionError, match="超过回归阈值"):
        _assert_within_budget(over, budget)


def test_warmup_boundary_uses_strictly_greater_than_three_times() -> None:
    """首样本恰好 3× 其余中位时保留；严格大于 3× 才丢弃。"""
    exact = BenchmarkResult(suite="e2e", scenario="stage-total", samples_ms=[3.0, 100.0, 1.0, 1.0])
    just_over = BenchmarkResult(suite="e2e", scenario="stage-total", samples_ms=[3.000001, 100.0, 1.0, 1.0])

    assert _median_ms(exact) == 2.0
    assert _median_ms(just_over) == 1.0


def test_scenario_match_rejects_missing_or_wrong_parameters() -> None:
    """suite/scenario 相同但预算参数缺失或值不同，都不能算命中阈值。"""
    budget = {
        "suite": "e2e",
        "scenario": "task-direct",
        "params": {"path": "human->w1"},
        "max_median_ms": 3.0,
    }
    exact = BenchmarkResult(
        suite="e2e", scenario="task-direct", samples_ms=[0.2], params={"path": "human->w1"}
    )
    extra = BenchmarkResult(
        suite="e2e",
        scenario="task-direct",
        samples_ms=[0.2],
        params={"path": "human->w1", "roles": 1},
    )
    missing = BenchmarkResult(suite="e2e", scenario="task-direct", samples_ms=[0.2], params={})
    wrong = BenchmarkResult(
        suite="e2e", scenario="task-direct", samples_ms=[0.2], params={"path": "human->pm"}
    )

    assert _matches(exact, budget)
    # 基准可以额外记录 chars/yaml_bytes/unit 等描述性参数，预算只声明关键维度。
    assert _matches(extra, budget)
    assert not _matches(missing, budget)
    assert not _matches(wrong, budget)


def test_p61_acceptance_baselines_stay_below_guard_ceilings() -> None:
    """P61 发布后基准与 P62 阈值整合：关键路径必须有阈值且至少保留 2× 余量。"""
    for suite, scenario, params, observed in P61_ACCEPTANCE_BASELINES:
        matches = [
            budget
            for budget in BUDGETS
            if budget["suite"] == suite
            and budget["scenario"] == scenario
            and all(budget["params"].get(name) == value for name, value in params.items())
        ]
        label = f"{suite}/{scenario}{params}"
        assert len(matches) == 1, f"P61 关键路径 {label} 匹配到 {len(matches)} 条阈值"
        ceiling = float(matches[0]["max_median_ms"])
        assert ceiling >= observed * 2, (
            f"P61 关键路径 {label} 观测 {observed}ms，阈值 {ceiling}ms 余量不足 2×"
        )


def test_duplicate_or_non_finite_budgets_are_rejected() -> None:
    """配置边界：重复场景、0/负数/NaN/Inf 阈值都不能通过。"""
    good = {
        "suite": "e2e",
        "scenario": "demo",
        "params": {"path": "human->w1"},
        "max_median_ms": 1.0,
        "reason": "demo",
    }

    with pytest.raises(AssertionError, match="重复定义"):
        _validate_budgets([good, dict(good)])

    for ceiling in (0.0, -1.0, math.inf, math.nan):
        bad = {**good, "max_median_ms": ceiling}
        with pytest.raises(AssertionError, match=r"有限数|正数"):
            _validate_budgets([bad])


def test_only_clear_warmup_samples_are_ignored() -> None:
    warm = BenchmarkResult(suite="e2e", scenario="stage-total", samples_ms=[10.0, 100.0, 0.1, 0.1])
    steady = BenchmarkResult(suite="e2e", scenario="stage-total", samples_ms=[1.0, 2.0, 1.0, 2.0])

    assert _median_ms(warm) == 0.1
    assert _median_ms(steady) == 1.5
