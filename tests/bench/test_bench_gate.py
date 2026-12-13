"""P32 基准回归门禁：JSON 归一化、阈值比较与退出码。"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / "tools" / "bench_gate.py"


@pytest.fixture(scope="module")
def bench_gate() -> ModuleType:
    spec = importlib.util.spec_from_file_location("bench_gate", TOOL)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # dataclass 在 exec 时通过 sys.modules 解析字符串注解，需先注册模块。
    sys.modules["bench_gate"] = module
    spec.loader.exec_module(module)
    return module


def _layered(scenario: str, median_ms: float, *, suite: str = "spec", roles: int | None = None) -> dict:
    row: dict = {"suite": suite, "scenario": scenario, "median_ms": median_ms, "n": 5}
    if roles is not None:
        row["params"] = {"roles": roles}
    return {"environment": {"python": "3.12"}, "results": [row]}


def _legacy(scenario: str, median: float, **fields: object) -> dict:
    return {"metadata": {"python": "3.12"}, "results": [{"scenario": scenario, "median": median, **fields}]}


def _write(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_load_samples_normalizes_both_benchmark_formats(bench_gate: ModuleType) -> None:
    layered = bench_gate.load_samples(_layered("load", 2.0, suite="spec", roles=8))
    legacy = bench_gate.load_samples(_legacy("launch", 3.0, agents=3))

    assert list(layered) == ["spec/load[roles=8]"]
    assert layered["spec/load[roles=8]"].median_ms == 2.0
    assert list(legacy) == ["e2e/launch[agents=3]"]
    assert legacy["e2e/launch[agents=3]"].median_ms == 3.0


def test_load_samples_rejects_duplicate_scenarios(bench_gate: ModuleType) -> None:
    payload = _layered("load", 1.0, roles=8)
    payload["results"].append(payload["results"][0])

    with pytest.raises(SystemExit, match="重复场景"):
        bench_gate.load_samples(payload)


def test_compare_reports_regressions_improvements_and_new_scenarios(bench_gate: ModuleType) -> None:
    baseline = bench_gate.load_samples(
        {
            "results": [
                {"suite": "spec", "scenario": "load", "params": {"roles": 8}, "median_ms": 2.0},
                {"suite": "e2e", "scenario": "task", "median": 1.0},
                {"suite": "pipeline", "scenario": "call", "median_ms": 1.0},
            ]
        }
    )
    current = bench_gate.load_samples(
        {
            "results": [
                {"suite": "spec", "scenario": "load", "params": {"roles": 8}, "median_ms": 3.0},
                {"suite": "e2e", "scenario": "task", "median": 1.0},
                {"suite": "pipeline", "scenario": "call", "median_ms": 0.5},
                {"suite": "spec", "scenario": "validate", "median_ms": 1.0},
            ]
        }
    )

    rows = bench_gate.compare(current, baseline, max_ratio=1.4)

    statuses = {row.key: row.status for row in rows}
    assert statuses["spec/load[roles=8]"] == "regressed"
    assert statuses["e2e/task"] == "ok"
    assert statuses["pipeline/call"] == "improved"
    assert statuses["spec/validate"] == "new"
    assert [row.key for row in bench_gate.regressions(rows)] == ["spec/load[roles=8]"]
    assert bench_gate.render_markdown(rows, max_ratio=1.4).count("回归") >= 2


def test_main_writes_baseline_then_fails_on_regression(
    bench_gate: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    current = _write(tmp_path / "current.json", _layered("load", 2.0))
    baseline = tmp_path / "baseline.json"
    report = tmp_path / "report.md"

    assert (
        bench_gate.main(
            ["--current", str(current), "--write-baseline", str(baseline), "--report", str(report)]
        )
        == 0
    )
    assert baseline.exists()
    assert "已写入基线" in report.read_text(encoding="utf-8")

    _write(current, _layered("load", 4.0))
    code = bench_gate.main(
        [
            "--current",
            str(current),
            "--baseline",
            str(baseline),
            "--max-ratio",
            "1.5",
            "--report",
            str(report),
        ]
    )

    assert code == 1
    assert "性能门禁失败" in capsys.readouterr().err
    assert "回归" in report.read_text(encoding="utf-8")


def test_main_warn_only_keeps_the_exit_code_green(
    bench_gate: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    baseline = _write(tmp_path / "baseline.json", _layered("load", 1.0))
    current = _write(tmp_path / "current.json", _layered("load", 5.0))

    code = bench_gate.main(
        [
            "--current",
            str(current),
            "--baseline",
            str(baseline),
            "--max-ratio",
            "1.0",
            "--warn-only",
            "--json",
        ]
    )

    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["regressions"] == 1
    assert summary["rows"][0]["status"] == "regressed"
    assert summary["rows"][0]["ratio"] == 5.0
