"""P58 统一 e2e 套件入口：计划、筛选、执行与报告。"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "e2e_suite.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("e2e_suite", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


suite = _load()


def test_full_plan_covers_the_merged_acceptance_scripts() -> None:
    plan = suite.build_plan(profile="full", only=(), skip=())

    assert [step.id for step in plan] == list(suite.FULL_STEPS)
    assert suite.FULL_STEPS == ("journey", "smoke", "members", "release")
    for step in plan:
        assert step.title
        assert step.description
        assert step.report_name.endswith(".md")
        assert step.timeout > 0


def test_quick_plan_and_only_keep_checklist_order() -> None:
    quick = suite.build_plan(profile="quick", only=(), skip=())
    assert [step.id for step in quick] == list(suite.QUICK_STEPS)

    selected = suite.build_plan(profile="quick", only=("release", "smoke"), skip=())
    assert [step.id for step in selected] == ["smoke", "release"]


def test_skip_and_unknown_ids_are_explicit() -> None:
    plan = suite.build_plan(profile="full", only=(), skip=("journey", "release"))
    assert [step.id for step in plan] == ["smoke", "members"]

    with pytest.raises(ValueError, match="未知步骤"):
        suite.build_plan(profile="full", only=("journey2",), skip=())
    with pytest.raises(ValueError, match="没有可执行"):
        suite.build_plan(profile="quick", only=(), skip=suite.QUICK_STEPS)


def test_dry_run_lists_commands_without_executing(tmp_path: Path) -> None:
    ctx = suite.Context(python=sys.executable, report_dir=tmp_path)
    results = suite.execute(suite.build_plan(profile="full"), ctx, dry_run=True)

    assert [result.status for result in results] == ["planned"] * len(suite.FULL_STEPS)
    assert all(result.command for result in results)
    assert all("scripts" in " ".join(result.command) for result in results)


def test_run_step_captures_success_and_failure(tmp_path: Path) -> None:
    ctx = suite.Context(python=sys.executable, report_dir=tmp_path)
    ok = suite.Step(
        id="ok",
        title="ok",
        description="ok",
        report_name="ok.md",
        command=lambda context: [context.python, "-c", "print('hello')"],
    )
    failed = suite.Step(
        id="failed",
        title="failed",
        description="failed",
        report_name="failed.md",
        command=lambda context: [context.python, "-c", "print('boom'); raise SystemExit(3)"],
    )

    ok_result = suite._run_step(ok, ctx)
    failed_result = suite._run_step(failed, ctx)

    assert ok_result.status == "passed"
    assert ok_result.exit_code == 0
    assert "hello" in ok_result.output_tail
    assert failed_result.status == "failed"
    assert failed_result.exit_code == 3
    assert "boom" in failed_result.output_tail


def test_parse_json_tolerates_log_prefix() -> None:
    data = suite._parse_json('progress\n{"ok": true, "total": 3}\n')

    assert data == {"ok": True, "total": 3}
    assert suite._parse_json("not json") == {}


def test_report_contains_evidence_and_failure_tail() -> None:
    passed_step = suite.Step(
        id="smoke",
        title="源码 smoke",
        description="init → turn → task → replay",
        report_name="smoke.md",
        command=lambda context: [context.python, "scripts/smoke_e2e.py"],
    )
    failed_step = suite.Step(
        id="release",
        title="发布端到端验收",
        description="录制 → 回放",
        report_name="release.md",
        command=lambda context: [context.python, "scripts/e2e_release.py"],
    )
    results = [
        suite.StepResult(
            step=passed_step,
            command=passed_step.command(suite.Context(sys.executable, Path("/tmp"))),
            status="passed",
            exit_code=0,
            duration_s=0.2,
            summary={
                "phases": [{"ok": True}] * 4,
                "task": {"id": "t1", "state": "succeeded", "result": {"artifact": "release-1"}},
                "replay": {"verified": True},
            },
        ),
        suite.StepResult(
            step=failed_step,
            command=failed_step.command(suite.Context(sys.executable, Path("/tmp"))),
            status="failed",
            exit_code=1,
            duration_s=0.3,
            output_tail="replay_diverged",
            summary={"ok": False, "total": 5, "passed": 4},
        ),
    ]
    summary = suite._summary(
        results,
        profile="full",
        only=(),
        skip=(),
        dry_run=False,
        keep_reports=False,
        started_at="2026-12-13T00:00:00+00:00",
        finished_at="2026-12-13T00:00:01+00:00",
        environment={
            "python": "3.12.0",
            "platform": "test",
            "cpu_count": 1,
            "git_head": "abc1234",
            "git_branch": "test",
            "git_dirty": False,
        },
    )

    assert summary["ok"] is False
    assert summary["total"] == 2
    assert summary["passed"] == 1
    assert summary["failed"] == 1

    text = suite._markdown(summary)
    assert "阶段 4/4" in text
    assert "t1=succeeded" in text
    assert "replay verified=true" in text
    assert "检查 4/5" in text
    assert "replay_diverged" in text
    assert "失败详情" in text
    assert (
        json.loads(json.dumps(summary["steps"]))[0]["evidence"]
        == '阶段 4/4；t1=succeeded；result={"artifact": "release-1"}；replay verified=true'
    )
