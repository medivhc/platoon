"""F-BUDGET-003 任务优先级：同一 agent 同时收到多个任务时按优先级与截止时间调度。

优先级是整数，数值越大越先执行；优先级相同时截止时间更早的优先，无截止时间视为最晚；
仍相同的按创建顺序 FIFO。任务快照暴露 `priority` 与 `deadline`，提交、委派、HTTP 与
CLI 入口都把这两个可选字段一路传下来。
"""

from __future__ import annotations

import pytest

from tests.e2e.harness import (
    ERR_INVALID_RECORDING,
    ERR_INVALID_REQUEST,
    WAIT,
    ScriptedModel,
    expect_error,
    stop_org,
    turn,
    wait_until,
)
from tests.support import dump_json, load_json

pytestmark = [pytest.mark.feature("F-BUDGET-003"), pytest.mark.later]


def _delegate_many(org, model, *delegations):
    """pm 在一轮里连续委派多个 dev 任务，返回根任务与 dev 实际收到任务的顺序。"""
    pm_turns = [turn("delegate", to="dev", **spec) for spec in delegations]
    model.script("pm", *pm_turns, WAIT)
    dev_turns = []
    for _ in delegations:
        dev_turns.extend([turn("report", progress="开始处理"), WAIT])
    model.script("dev", *dev_turns)

    root = org.submit("根目标", "根验收", to="pm")
    wait_until(
        lambda: org.task(root)["children"],
        lambda ids: len(ids) == len(delegations),
        what="父任务派出全部子任务",
    )
    wait_until(
        lambda: [org.task(cid)["progress"] for cid in org.task(root)["children"]],
        lambda progress: all(len(items) >= 1 for items in progress),
        what="所有子任务都执行过一轮",
    )
    observed = [o["task"]["goal"] for o in model.observations("dev", "task_assigned")]
    return root, observed


def test_F_BUDGET_003_a_higher_priority_runs_before_lower_priority(launch, model):
    org = launch()
    root, observed = _delegate_many(
        org,
        model,
        {"goal": "低优先级", "acceptance": "-", "priority": 1, "deadline": "2026-12-20T00:00:00Z"},
        {"goal": "高优先级", "acceptance": "-", "priority": 5},
    )

    assert observed == ["高优先级", "低优先级"], "优先级更高的任务应先执行，即使对方截止时间更早"
    children = {org.task(cid)["goal"]: org.task(cid) for cid in org.task(root)["children"]}
    assert children["高优先级"]["priority"] == 5
    assert children["低优先级"]["priority"] == 1
    assert children["高优先级"]["deadline"] is None
    assert children["低优先级"]["deadline"] == "2026-12-20T00:00:00Z"


def test_F_BUDGET_003_b_same_priority_prefers_the_earlier_deadline(launch, model):
    org = launch()
    root, observed = _delegate_many(
        org,
        model,
        {
            "goal": "晚截止",
            "acceptance": "-",
            "priority": 3,
            "deadline": "2026-12-21T02:00:00Z",
        },
        {
            "goal": "早截止",
            "acceptance": "-",
            "priority": 3,
            "deadline": "2026-12-21T09:00:00+08:00",
        },
    )

    assert observed == ["早截止", "晚截止"], "同级任务应按真实时间比较截止时间，而不是按字符串字面量"
    deadlines = {org.task(cid)["goal"]: org.task(cid)["deadline"] for cid in org.task(root)["children"]}
    assert deadlines == {
        "早截止": "2026-12-21T09:00:00+08:00",
        "晚截止": "2026-12-21T02:00:00Z",
    }


def test_F_BUDGET_003_c_missing_deadline_runs_last_and_full_ties_keep_fifo(launch, model):
    org = launch()
    root, observed = _delegate_many(
        org,
        model,
        {"goal": "无截止", "acceptance": "-", "priority": 2},
        {
            "goal": "有截止先",
            "acceptance": "-",
            "priority": 2,
            "deadline": "2026-12-21T23:00:00Z",
        },
        {
            "goal": "有截止后",
            "acceptance": "-",
            "priority": 2,
            "deadline": "2026-12-21T23:00:00Z",
        },
    )

    assert observed == ["有截止先", "有截止后", "无截止"]
    children = org.task(root)["children"]
    assert [org.task(cid)["goal"] for cid in children] == ["无截止", "有截止先", "有截止后"]
    assert [org.task(cid)["progress"][0] for cid in children] == [
        "开始处理",
        "开始处理",
        "开始处理",
    ]


def test_F_BUDGET_003_d_submit_exposes_priority_and_deadline_with_defaults(launch, model):
    org = launch()
    model.script("pm", WAIT, WAIT)

    explicit = org.submit(
        "高优任务",
        "验收",
        to="pm",
        priority=7,
        deadline="2026-12-22T08:00:00Z",
    )
    explicit_task = org.wait_task(explicit, "accepted", "running")
    assert explicit_task["priority"] == 7
    assert explicit_task["deadline"] == "2026-12-22T08:00:00Z"

    default = org.submit("默认任务", "验收", to="pm")
    default_task = org.wait_task(default, "accepted", "running")
    assert default_task["priority"] == 0
    assert default_task["deadline"] is None


def test_F_BUDGET_003_e_invalid_priority_or_deadline_is_a_contract_error(launch, model):
    org = launch()
    for kwargs in (
        {"priority": True},
        {"priority": 1.5},
        {"priority": "high"},
        {"deadline": 123},
        {"deadline": "not-a-date"},
        {"deadline": ""},
    ):
        expect_error(
            lambda kwargs=kwargs: org.submit("坏任务", "-", to="pm", **kwargs),
            ERR_INVALID_REQUEST,
        )
    assert org.tasks_snapshot() == {}, "非法提交不应创建任务"

    model.script(
        "pm",
        turn("delegate", to="dev", goal="坏优先级", acceptance="-", priority="high"),
        turn("delegate", to="dev", goal="坏截止", acceptance="-", deadline="not-a-date"),
        turn(
            "delegate",
            to="dev",
            goal="有效子任务",
            acceptance="-",
            priority=4,
            deadline="2026-12-22T00:00:00Z",
        ),
        WAIT,
    )
    model.script("dev", WAIT)
    root = org.submit("根目标", "根验收", to="pm")
    results = wait_until(
        lambda: model.action_results("pm", "delegate"),
        lambda items: len(items) == 3,
        what="pm 的三次委派都得到结果",
    )
    assert [item["ok"] for item in results] == [False, False, True]
    assert results[0]["error"] == ERR_INVALID_REQUEST
    assert results[1]["error"] == ERR_INVALID_REQUEST
    assert results[2]["result"]["task"]["priority"] == 4
    assert results[2]["result"]["task"]["deadline"] == "2026-12-22T00:00:00Z"

    children = org.task(root)["children"]
    assert len(children) == 1, "被拒绝的委派不应创建子任务"
    child = org.task(children[0])
    assert child["goal"] == "有效子任务"
    assert child["priority"] == 4
    assert child["deadline"] == "2026-12-22T00:00:00Z"


def test_F_BUDGET_003_f_replay_preserves_priority_deadline_and_order(api, launch, model, tmp_path):
    org = launch()
    model.script(
        "pm",
        turn("delegate", to="dev", goal="低优先级", acceptance="-", priority=1),
        turn(
            "delegate",
            to="dev",
            goal="高优先级",
            acceptance="-",
            priority=6,
            deadline="2026-12-22T00:00:00Z",
        ),
        WAIT,
    )
    model.script("dev", turn("report", progress="先做"), WAIT, turn("report", progress="后做"), WAIT)
    root = org.submit(
        "根目标",
        "根验收",
        to="pm",
        priority=9,
        deadline="2026-12-23T00:00:00Z",
    )
    wait_until(
        lambda: org.task(root)["children"],
        lambda ids: len(ids) == 2,
        what="父任务派出两个子任务",
    )
    wait_until(
        lambda: [org.task(cid)["progress"] for cid in org.task(root)["children"]],
        lambda progress: all(len(items) >= 1 for items in progress),
        what="两个子任务都执行过一轮",
    )
    observed = [o["task"]["goal"] for o in model.observations("dev", "task_assigned")]
    assert observed == ["高优先级", "低优先级"]

    path = org.export_recording(tmp_path / "priority.rec")
    recording = api.load_recording(path)
    submit_action = next(a for a in recording["human_actions"] if a["action"] == "submit")
    assert submit_action["payload"]["priority"] == 9
    assert submit_action["payload"]["deadline"] == "2026-12-23T00:00:00Z"

    replayed = api.replay(path, model=ScriptedModel())
    try:
        replayed_root = replayed.task(root)
        assert replayed_root["priority"] == 9
        assert replayed_root["deadline"] == "2026-12-23T00:00:00Z"
        replayed_children = {
            replayed.task(cid)["goal"]: replayed.task(cid)
            for cid in replayed_root["children"]
        }
        assert replayed_children["高优先级"]["priority"] == 6
        assert replayed_children["高优先级"]["deadline"] == "2026-12-22T00:00:00Z"
        assert replayed_children["低优先级"]["priority"] == 1
        assert replayed_children["低优先级"]["deadline"] is None
    finally:
        stop_org(replayed)


def test_F_BUDGET_003_g_old_recording_without_schedule_fields_still_replays(api, launch, model, tmp_path):
    """旧录制没有 priority/deadline 字段时按默认值回放，不因任务快照多字段而分叉。"""
    org = launch()
    model.script("pm", WAIT)
    root = org.submit(
        "旧任务",
        "旧验收",
        to="pm",
        priority=4,
        deadline="2026-12-22T00:00:00Z",
    )
    org.wait_task(root, "running")
    path = org.export_recording(tmp_path / "old.rec")

    def strip(value):
        if isinstance(value, dict):
            return {
                key: strip(item)
                for key, item in value.items()
                if key not in {"priority", "deadline"}
            }
        if isinstance(value, list):
            return [strip(item) for item in value]
        return value

    old_path = tmp_path / "old-stripped.rec"
    dump_json(old_path, strip(load_json(path)))
    recorded = api.load_recording(old_path)
    assert "priority" not in recorded["tasks"][root]
    assert "deadline" not in recorded["tasks"][root]

    replayed = api.replay(old_path, model=ScriptedModel())
    try:
        replayed_task = replayed.task(root)
        assert replayed_task["priority"] == 0
        assert replayed_task["deadline"] is None
        assert replayed_task["state"] == "running"
    finally:
        stop_org(replayed)

    result = api.compare(old_path)
    assert result["changed"] is False


def test_F_BUDGET_003_h_malformed_schedule_metadata_in_recording_is_rejected(api, launch, model, tmp_path):
    org = launch()
    model.script("pm", WAIT)
    root = org.submit("待校验任务", "验收", to="pm")
    org.wait_task(root, "running")
    base = org.export_recording(tmp_path / "base.rec")

    cases = []
    data = load_json(base)
    data["tasks"][root]["priority"] = "high"
    cases.append(("bad-task-priority", data))

    data = load_json(base)
    data["tasks"][root]["deadline"] = 123
    cases.append(("bad-task-deadline", data))

    data = load_json(base)
    submit = next(item for item in data["human_actions"] if item["action"] == "submit")
    submit["payload"]["priority"] = True
    cases.append(("bad-action-priority", data))

    for name, tampered in cases:
        path = tmp_path / f"{name}.rec"
        dump_json(path, tampered)
        expect_error(lambda path=path: api.load_recording(path), ERR_INVALID_RECORDING)
