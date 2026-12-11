"""阶段三：回放对比（F-REC-003）。"""

from __future__ import annotations

import json

import pytest

from tests.e2e.harness import (
    ERR_INVALID_RECORDING,
    WAIT,
    ScriptedModel,
    expect_error,
    turn,
)

pytestmark = pytest.mark.v2


def _baseline(launch, model):
    """跑一次最小闭环：pm 委派 → dev 交付 → pm 验收 → pm 交付给人类。"""
    model.script(
        "pm",
        turn("delegate", to="dev", goal="写代码", acceptance="能跑"),
        WAIT,
        turn("accept"),
        turn("deliver", status="success", artifact="release-1"),
    )
    model.script("dev", turn("deliver", status="success", artifact="login.py"))
    org = launch()
    root = org.submit("交付登录功能", "可以登录", to="pm")
    org.wait_task(root, "succeeded")
    return org, root


def _diff(result, kind, **fields):
    for item in result["differences"]:
        if item.get("kind") == kind and all(item.get(key) == value for key, value in fields.items()):
            return item
    raise AssertionError(f"没有找到差异 {kind} {fields}：{result['differences']}")


@pytest.mark.feature("F-REC-003")
def test_F_REC_003_a_compare_without_changes_reports_no_differences(api, launch, model, tmp_path):
    org, root = _baseline(launch, model)
    path = org.export_recording(tmp_path / "run.rec")
    before = path.read_bytes()

    result = api.compare(path)

    assert result["changed"] is False
    assert result["differences"] == []
    assert result["baseline"]["tasks"][root]["state"] == "succeeded"
    assert result["candidate"]["tasks"][root]["state"] == "succeeded"
    assert result["baseline"]["budget"] == result["candidate"]["budget"]
    assert result["human_actions"] == {"recorded": 1, "applied": 1}
    assert path.read_bytes() == before, "对比不应修改原录制"


@pytest.mark.feature("F-REC-003")
def test_F_REC_003_b_compare_reports_a_budget_change(api, launch, model, spec, tmp_path):
    org, root = _baseline(launch, model)
    path = org.export_recording(tmp_path / "run.rec")
    baseline = api.compare(path)

    spec.roles["pm"]["budget"] = 0
    candidate_spec = spec.write(tmp_path / "candidate.yaml")
    result = api.compare(path, spec=candidate_spec)

    assert result["changed"] is True
    _diff(result, "task", task=root, field="state", baseline="succeeded", candidate="failed")
    _diff(result, "task", task=root, field="failure_reason", baseline=None, candidate="budget_exhausted")
    _diff(result, "budget", agent="pm", field="limit", baseline=10_000, candidate=0)
    assert result["candidate"]["model_calls"]["total"] == 0
    assert baseline["candidate"]["model_calls"]["total"] > 0


@pytest.mark.feature("F-REC-003")
def test_F_REC_003_c_compare_uses_a_new_model_script(api, launch, model, tmp_path):
    org, root = _baseline(launch, model)
    path = org.export_recording(tmp_path / "run.rec")

    candidate_model = ScriptedModel().script(
        "pm",
        turn("deliver", status="failure", reason="新模型无法完成"),
    )
    result = api.compare(path, model=candidate_model)

    assert result["changed"] is True
    _diff(result, "task", task=root, field="state", baseline="succeeded", candidate="failed")
    _diff(
        result,
        "task",
        task=root,
        field="failure_reason",
        baseline=None,
        candidate="新模型无法完成",
    )
    _diff(result, "task", task=root, field="result", baseline={"artifact": "release-1"}, candidate=None)
    assert len(candidate_model.calls) == 1
    assert result["candidate"]["model_calls"]["total"] == 1
    assert result["baseline"]["model_calls"]["total"] > 1


@pytest.mark.feature("F-REC-003")
def test_F_REC_003_e_compare_supports_recordings_without_snapshots(api, launch, model, tmp_path):
    """旧录制没有 tasks/budget 时，只比较能还原的任务终态，不误报差异。"""
    org, _ = _baseline(launch, model)
    path = org.export_recording(tmp_path / "run.rec")
    data = json.loads(path.read_text(encoding="utf-8"))
    data.pop("tasks")
    data.pop("budget")
    legacy = tmp_path / "legacy.rec"
    legacy.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    result = api.compare(legacy)

    assert result["changed"] is False
    assert result["differences"] == []
    assert set(result["baseline"]["tasks"]["t1"]) == {"state"}


@pytest.mark.feature("F-REC-003")
def test_F_REC_003_d_compare_rejects_a_broken_recording(api, tmp_path):
    path = tmp_path / "broken.rec"
    path.write_text(
        json.dumps({"version": 1, "messages": [], "task_events": [], "model_calls": []}),
        encoding="utf-8",
    )

    expect_error(lambda: api.compare(path), ERR_INVALID_RECORDING)
