"""F-EVO-001 经验沉淀。

任务成功、被打回或失败时，执行方 agent 的确定性经验库会追加一条带来源任务 ID 的
经验；同类任务在非脚本模型的决策上下文中参考最近三条匹配经验。经验沉淀不新增
模型调用、不消耗预算，也不改变录制格式；回放与对比会从任务状态转换重建同一份库。
"""

from __future__ import annotations

import pytest

from tests.e2e.flows import ACCEPT, GOAL, delegate_to_dev, deliver_ok
from tests.e2e.harness import (
    WAIT,
    ScriptedModel,
    expect_error,
    reply,
    stop_org,
    turn,
    wait_until,
)
from tests.support import load_json

pytestmark = [pytest.mark.feature("F-EVO-001"), pytest.mark.later]

EXPERIENCE_FIELDS = {
    "id",
    "agent",
    "task",
    "kind",
    "goal",
    "acceptance",
    "reason",
    "summary",
}


def test_F_EVO_001_a_rejection_and_success_are_recorded_with_source_task(launch, model):
    org = launch()
    _, child = delegate_to_dev(
        org,
        model,
        dev=[deliver_ok("login_v1.py"), deliver_ok("login_v2.py")],
        pm_after=[turn("reject", reason="缺少错误处理"), turn("accept")],
    )
    org.wait_task(child["id"], "succeeded")

    entries = org.experiences("dev")
    assert [entry["kind"] for entry in entries] == ["rejection", "success"]
    rejection, success = entries
    for expected_id, entry in zip(("e1", "e2"), entries, strict=True):
        assert set(entry) == EXPERIENCE_FIELDS
        assert entry["id"] == expected_id
        assert entry["agent"] == "dev"
        assert entry["task"] == child["id"]
        assert entry["goal"] == GOAL
        assert entry["acceptance"] == ACCEPT
    assert rejection["reason"] == "缺少错误处理"
    assert "缺少错误处理" in rejection["summary"]
    assert child["id"] in rejection["summary"]
    assert success["reason"] is None
    assert child["id"] in success["summary"]
    assert org.experiences("pm") == []
    assert org.experiences("qa") == []


def test_F_EVO_001_b_failure_records_reason(launch, model):
    org = launch()
    model.script("dev", turn("deliver", status="failure", reason="测试无法通过"))
    task = org.submit("实现登录接口", "单测通过", to="dev")
    failed = org.wait_task(task, "failed")

    [entry] = org.experiences("dev")
    assert entry["kind"] == "failure"
    assert entry["task"] == task
    assert entry["reason"] == failed["failure_reason"] == "测试无法通过"
    assert "测试无法通过" in entry["summary"]
    assert task in entry["summary"]


def test_F_EVO_001_c_budget_failure_also_records_experience(spec, launch, model):
    spec.roles["dev"]["budget"] = 10
    org = launch()
    model.script("dev", turn("spend", amount=20))
    task = org.submit("消耗预算", "完成", to="dev")
    failed = org.wait_task(task, "failed")

    assert failed["failure_reason"] == "budget_exhausted"
    [entry] = org.experiences("dev")
    assert entry["kind"] == "failure"
    assert entry["task"] == task
    assert entry["reason"] == "budget_exhausted"


def test_F_EVO_001_d_cancel_is_not_recorded(launch, model):
    org = launch()
    model.script("dev", deliver_ok("login.py"), turn("report", progress="进行中"), WAIT)
    first = org.submit("实现登录接口", "单测通过", to="dev")
    org.wait_task(first, "succeeded")
    second = org.submit("重写登录接口", "单测通过", to="dev")
    org.wait_task(second, "running")
    wait_until(
        lambda: org.task(second)["progress"],
        lambda progress: progress == ["进行中"],
        what="dev 汇报进度",
    )
    org.cancel(second)
    org.wait_task(second, "cancelled")

    entries = org.experiences("dev")
    assert [entry["task"] for entry in entries] == [first]
    assert entries[0]["kind"] == "success"


def test_F_EVO_001_e_libraries_are_isolated_and_returned_as_copies(launch, model):
    org = launch()
    model.script("dev", turn("deliver", status="failure", reason="dev 失败"))
    model.script("qa", turn("deliver", status="failure", reason="qa 失败"))
    dev_task = org.submit("实现登录接口", "单测通过", to="dev")
    org.wait_task(dev_task, "failed")
    qa_task = org.submit("检查登录接口", "单测通过", to="qa")
    org.wait_task(qa_task, "failed")

    dev_entries = org.experiences("dev")
    qa_entries = org.experiences("qa")
    assert [entry["task"] for entry in dev_entries] == [dev_task]
    assert [entry["task"] for entry in qa_entries] == [qa_task]
    assert all(entry["agent"] == "dev" for entry in dev_entries)
    assert all(entry["agent"] == "qa" for entry in qa_entries)

    all_entries = org.experiences()
    assert [entry["task"] for entry in all_entries] == [dev_task, qa_task]
    assert [entry["id"] for entry in all_entries] == ["e1", "e2"]

    dev_entries[0]["reason"] = "被篡改"
    dev_entries.clear()
    assert org.experiences("dev")[0]["reason"] == "dev 失败"
    expect_error(lambda: org.experiences("ghost"), "unknown_agent")


def test_F_EVO_001_f_matching_experience_is_injected_into_decision_context(spec, launch, llm):
    spec.roles["dev"]["model"] = "fake-dev"
    org = launch()

    llm.answer("fake-dev", reply("deliver", status="failure", reason="测试未通过", cost=1))
    first = org.submit("实现登录接口", "单测通过", to="dev")
    org.wait_task(first, "failed")

    llm.answer("fake-dev", reply("deliver", status="success", artifact="login.py", cost=1))
    second = org.submit("实现登录接口", "单测通过", to="dev")
    org.wait_task(second, "succeeded")

    llm.answer("fake-dev", reply("deliver", status="success", artifact="docs.md", cost=1))
    third = org.submit("撰写发布文档", "说明清晰", to="dev")
    org.wait_task(third, "succeeded")

    requests = llm.requests_for("fake-dev")
    assert len(requests) == 3
    first_prompt = llm.prompt_text(requests[0])
    second_prompt = llm.prompt_text(requests[1])
    third_prompt = llm.prompt_text(requests[2])

    assert "历史经验：" not in first_prompt
    assert "历史经验：" in second_prompt
    assert "测试未通过" in second_prompt
    assert first in second_prompt
    assert "历史经验：" not in third_prompt
    assert "测试未通过" not in third_prompt

    entries = org.experiences("dev")
    assert [entry["kind"] for entry in entries] == ["failure", "success", "success"]
    assert [entry["task"] for entry in entries] == [first, second, third]


def test_F_EVO_001_g_context_keeps_three_recent_experiences_per_agent(spec, launch, llm):
    spec.roles["dev"]["model"] = "fake-dev"
    spec.roles["qa"]["model"] = "fake-qa"
    org = launch()

    for index in range(1, 5):
        llm.answer("fake-dev", reply("deliver", status="failure", reason=f"原因{index}", cost=1))
        task = org.submit("实现登录接口", "单测通过", to="dev")
        org.wait_task(task, "failed")
    llm.answer("fake-dev", reply("deliver", status="success", artifact="login.py", cost=1))
    final = org.submit("实现登录接口", "单测通过", to="dev")
    org.wait_task(final, "succeeded")

    last_prompt = llm.prompt_text(llm.requests_for("fake-dev")[-1])
    assert "历史经验：" in last_prompt
    for expected in ("原因2", "原因3", "原因4"):
        assert expected in last_prompt
    assert "原因1" not in last_prompt
    assert last_prompt.index("原因4") < last_prompt.index("原因3") < last_prompt.index("原因2")

    llm.answer("fake-qa", reply("deliver", status="success", artifact="qa.md", cost=1))
    qa_task = org.submit("实现登录接口", "单测通过", to="qa")
    org.wait_task(qa_task, "succeeded")
    qa_prompt = llm.prompt_text(llm.requests_for("fake-qa")[-1])
    assert "历史经验：" not in qa_prompt
    assert "原因4" not in qa_prompt


def test_F_EVO_001_h_replay_and_compare_rebuild_the_same_experiences(
    api, launch, model, tmp_path
):
    org = launch()
    model.script(
        "dev",
        turn("deliver", status="failure", reason="测试未通过"),
        deliver_ok("login.py"),
    )
    first = org.submit("实现登录接口", "单测通过", to="dev")
    org.wait_task(first, "failed")
    second = org.submit("实现登录接口", "单测通过", to="dev")
    org.wait_task(second, "succeeded")

    expected = org.experiences()
    assert [entry["kind"] for entry in expected] == ["failure", "success"]
    path = org.export_recording(tmp_path / "evo.rec")
    recorded = load_json(path)
    assert recorded["version"] == 1

    replayed = api.replay(path, model=ScriptedModel())
    try:
        assert replayed.experiences() == expected
        assert replayed.experiences("dev") == expected
        assert replayed.experiences("pm") == []
    finally:
        stop_org(replayed)

    assert api.compare(path)["changed"] is False
