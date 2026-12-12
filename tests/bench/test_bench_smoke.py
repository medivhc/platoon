"""基准基础设施的冒烟测试：保证脚本能跑、统计正确、阶段拆解自洽。

完整的性能测量不放进默认 pytest：它会受机器抖动影响，也不应该在每次提交时拖慢 CI。
这里只跑极小样本，验证基准脚本本身的正确性。
"""

from __future__ import annotations

import json
import tempfile

import pytest

from tests.bench import bench_decision, bench_e2e, bench_pipeline, bench_spec
from tests.bench.__main__ import main
from tests.bench.support import BenchmarkResult, environment


def test_summary_matches_documented_statistics() -> None:
    result = BenchmarkResult(
        suite="demo",
        scenario="sample",
        samples_ms=[1.0, 2.0, 3.0, 4.0],
    )

    summary = result.summary()

    assert summary["n"] == 4
    assert summary["median_ms"] == 2.5
    assert summary["mean_ms"] == 2.5
    assert summary["p95_ms"] == pytest.approx(3.85)
    assert summary["ops_per_s"] == 400.0


def test_environment_records_reproduction_metadata() -> None:
    env = environment()

    assert env["python"]
    assert env["platform"]
    assert env["cpu_count"]
    assert env["cpu_count"] > 0
    assert env["git_head"]
    assert env["measured_at"]


def test_spec_benchmark_covers_every_load_layer() -> None:
    results = bench_spec.run(roles=(1,), repeat=2)

    scenarios = {row.scenario for row in results}
    assert scenarios == {"yaml-parse", "validate", "parse", "load", "to-dict"}
    for row in results:
        assert row.samples_ms
        assert all(value >= 0 for value in row.samples_ms)
        assert row.params["roles"] == 1


def test_decision_benchmark_covers_context_parse_and_decide() -> None:
    results = bench_decision.run(repeat=2)

    build = [row for row in results if row.scenario == "build-messages"]
    parse = [row for row in results if row.scenario == "parse"]
    decide = [row for row in results if row.scenario == "decide"]

    assert {row.params["context"] for row in build} == {"small", "large"}
    assert {row.params["input"] for row in parse} == {
        "valid-deliver",
        "valid-deliver-4k",
        "invalid-json",
        "unknown-action",
        "missing-field",
    }
    assert {row.params["outcome"] for row in decide} == {"valid", "invalid"}
    assert all(row.samples_ms for row in results)


def test_pipeline_benchmark_covers_dispatch_actions_state_and_recording() -> None:
    results = bench_pipeline.run(repeat=2, snapshot_sizes=(1, 100))

    scenarios = {row.scenario for row in results}
    assert {
        "task-create",
        "task-lifecycle",
        "task-transition",
        "task-progress",
        "task-result",
        "task-snapshot",
        "task-cancel",
        "action-delegate",
        "action-report",
        "action-deliver",
        "action-accept",
        "action-publish",
        "scheduler-call",
        "snapshot-publish",
        "recorder-export",
    } == scenarios
    for row in results:
        assert row.samples_ms
        assert all(value >= 0 for value in row.samples_ms)


def test_pipeline_benchmark_isolates_org_state_from_shared_temp(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """Org 持久化不能污染固定 /tmp 路径；遗留或损坏的成员状态不应影响基准。"""
    legacy = tmp_path / "platoon-bench-org-snapshot"
    legacy.mkdir()
    (legacy / "members.json").write_text("{not-json", encoding="utf-8")
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))

    results = bench_pipeline.run(repeat=1, snapshot_sizes=(1,))

    assert {row.scenario for row in results} >= {"snapshot-publish"}
    assert all(row.samples_ms for row in results)


def test_e2e_quick_run_is_consistent_and_stage_breakdown_adds_up() -> None:
    results = bench_e2e.quick()

    scenarios = {row.scenario for row in results}
    assert {"launch", "task-direct", "task-pm", "task-throughput"} <= scenarios
    assert "stage-total" in scenarios

    pm_stage_names = {
        "stage-total",
        "stage-submit-to-dispatch",
        "stage-delegate-to-worker",
        "stage-deliver-to-accept",
        "stage-accept-to-deliver",
        "stage-deliver-to-terminal",
    }
    pm_stages = {
        row.scenario: row.samples_ms
        for row in results
        if row.scenario in pm_stage_names and row.params.get("pipeline") == "human->pm->w1->pm"
    }
    assert set(pm_stages) == pm_stage_names
    total = pm_stages["stage-total"][0]
    parts = sum(pm_stages[name][0] for name in pm_stage_names if name != "stage-total")
    assert total == pytest.approx(parts, rel=1e-6, abs=1e-6)


def test_cli_writes_markdown_and_json_outputs(tmp_path, capsys) -> None:
    markdown_path = tmp_path / "bench.md"
    assert main(["--suite", "decision", "--repeat", "1", "--output", str(markdown_path)]) == 0
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "### 决策链路" in markdown
    assert "| parse |" in markdown
    assert "测量提交" in markdown
    assert "已写入" in capsys.readouterr().err

    json_path = tmp_path / "bench.json"
    assert (
        main(
            [
                "--suite",
                "pipeline",
                "--repeat",
                "1",
                "--snapshot-sizes",
                "1",
                "--json",
                "--output",
                str(json_path),
            ]
        )
        == 0
    )
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["environment"]["python"]
    assert payload["environment"]["git_head"]
    assert {row["suite"] for row in payload["results"]} == {"pipeline"}
    assert any(row["scenario"] == "snapshot-publish" for row in payload["results"])
