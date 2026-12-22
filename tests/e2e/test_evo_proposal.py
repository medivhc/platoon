"""F-EVO-002 自我改进提案。

agent 在未结束的当前任务中引用自己的经验提出带版本号的提案，提案只记录不生效；
不新增模型调用、不消耗预算，也不改变录制格式；回放与对比由动作确定性地重建提案库。
"""

from __future__ import annotations

import pytest

from tests.e2e.flows import deliver_ok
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

pytestmark = [pytest.mark.feature("F-EVO-002"), pytest.mark.later]

PROPOSAL_FIELDS = {
    "id",
    "agent",
    "version",
    "field",
    "content",
    "rationale",
    "evidence",
    "status",
}


def test_F_EVO_002_a_agent_proposes_from_own_experience(launch, model):
    org = launch()
    model.script(
        "dev",
        turn("deliver", status="failure", reason="缺少错误处理"),
        turn(
            "propose_evolution",
            field="duty",
            content="先写测试再实现",
            rationale="上次因缺少错误处理失败",
            evidence=["e1"],
        ),
        deliver_ok("login.py"),
    )
    first = org.submit("实现登录接口", "单测通过", to="dev")
    org.wait_task(first, "failed")
    second = org.submit("实现登录接口", "单测通过", to="dev")
    org.wait_task(second, "succeeded")

    [proposal] = org.evolutions("dev")
    assert set(proposal) == PROPOSAL_FIELDS
    assert proposal == {
        "id": "p1",
        "agent": "dev",
        "version": 1,
        "field": "duty",
        "content": "先写测试再实现",
        "rationale": "上次因缺少错误处理失败",
        "evidence": ["e1"],
        "status": "proposed",
    }
    assert org.evolutions() == [proposal]
    assert org.evolutions("pm") == []
    assert org.evolutions("qa") == []

    results = model.action_results("dev", "propose_evolution")
    assert results == [
        {
            "event": "action_result",
            "action": "propose_evolution",
            "ok": True,
            "result": {"proposal": proposal},
            "error": None,
        }
    ]

    agent = org.agents()["dev"]
    assert agent["duty"] is None
    assert set(agent) == {"role", "reports_to", "state", "model", "duty"}
    assert org.usage("dev")["spend"] == 0
    assert org.usage("dev")["model_cost"] == 0


def test_F_EVO_002_b_versions_are_per_agent_with_global_ids(launch, model):
    org = launch()
    model.script(
        "dev",
        deliver_ok("d1.py"),
        turn("propose_evolution", field="duty", content="职责一", evidence=["e1"]),
        deliver_ok("d2.py"),
        turn(
            "propose_evolution",
            field="habit",
            content="习惯二",
            rationale="复用两次经验",
            evidence=["e1", "e2"],
        ),
        deliver_ok("d3.py"),
    )
    model.script(
        "qa",
        turn("deliver", status="failure", reason="qa 失败"),
        turn("propose_evolution", field="duty", content="qa 职责", evidence=["e4"]),
        deliver_ok("q1.py"),
    )
    for goal in ("任务一", "任务二", "任务三"):
        task = org.submit(goal, "通过", to="dev")
        org.wait_task(task, "succeeded")
    qa_first = org.submit("qa 任务一", "通过", to="qa")
    org.wait_task(qa_first, "failed")
    qa_second = org.submit("qa 任务二", "通过", to="qa")
    org.wait_task(qa_second, "succeeded")

    dev_proposals = org.evolutions("dev")
    assert [(p["id"], p["version"]) for p in dev_proposals] == [("p1", 1), ("p2", 2)]
    assert dev_proposals[0]["rationale"] is None
    assert dev_proposals[1]["rationale"] == "复用两次经验"
    assert dev_proposals[1]["evidence"] == ["e1", "e2"]

    qa_proposals = org.evolutions("qa")
    assert [(p["id"], p["version"]) for p in qa_proposals] == [("p3", 1)]

    all_proposals = org.evolutions()
    assert [p["id"] for p in all_proposals] == ["p1", "p2", "p3"]
    assert [p["agent"] for p in all_proposals] == ["dev", "dev", "qa"]


def test_F_EVO_002_c_library_is_isolated_and_returned_as_copies(launch, model):
    org = launch()
    model.script(
        "dev",
        turn("deliver", status="failure", reason="dev 失败"),
        turn("propose_evolution", field="duty", content="dev 职责", evidence=["e1"]),
        deliver_ok("dev.py"),
    )
    model.script(
        "qa",
        turn("deliver", status="failure", reason="qa 失败"),
        turn("propose_evolution", field="habit", content="qa 习惯", evidence=["e3"]),
        deliver_ok("qa.py"),
    )
    dev_first = org.submit("dev 任务一", "通过", to="dev")
    org.wait_task(dev_first, "failed")
    dev_second = org.submit("dev 任务二", "通过", to="dev")
    org.wait_task(dev_second, "succeeded")
    qa_first = org.submit("qa 任务一", "通过", to="qa")
    org.wait_task(qa_first, "failed")
    qa_second = org.submit("qa 任务二", "通过", to="qa")
    org.wait_task(qa_second, "succeeded")

    dev_entries = org.evolutions("dev")
    qa_entries = org.evolutions("qa")
    assert [p["id"] for p in dev_entries] == ["p1"]
    assert [p["id"] for p in qa_entries] == ["p2"]
    assert all(p["agent"] == "dev" for p in dev_entries)
    assert all(p["agent"] == "qa" for p in qa_entries)
    assert [p["id"] for p in org.evolutions()] == ["p1", "p2"]

    dev_entries[0]["content"] = "被篡改"
    dev_entries[0]["evidence"].append("e99")
    dev_entries.clear()
    assert org.evolutions("dev")[0]["content"] == "dev 职责"
    assert org.evolutions("dev")[0]["evidence"] == ["e1"]
    expect_error(lambda: org.evolutions("ghost"), "unknown_agent")


def test_F_EVO_002_d_invalid_proposals_are_rejected_without_side_effects(launch, model):
    org = launch()
    model.script("qa", turn("deliver", status="failure", reason="qa 失败"))
    qa_task = org.submit("qa 任务", "通过", to="qa")
    org.wait_task(qa_task, "failed")

    model.script(
        "dev",
        turn("deliver", status="failure", reason="dev 失败"),
        turn("propose_evolution", field="tools", content="合法内容", evidence=["e2"]),
        turn("propose_evolution", field="duty", content="   ", evidence=["e2"]),
        turn("propose_evolution", field="duty", content="合法内容", evidence=[]),
        turn("propose_evolution", field="duty", content="合法内容", evidence=["e2", "e2"]),
        turn("propose_evolution", field="duty", content="合法内容", evidence=["e99"]),
        turn("propose_evolution", field="duty", content="合法内容", evidence=["e1"]),
        turn(
            "propose_evolution",
            field="duty",
            content="合法内容",
            rationale=123,
            evidence=["e2"],
        ),
        turn("propose_evolution", field="duty", content="合法内容"),
        turn(
            "propose_evolution",
            field="duty",
            content="合法内容",
            rationale="   ",
            evidence=["e2"],
        ),
        turn(
            "propose_evolution",
            field="habit",
            content="交付前运行测试",
            rationale="上次失败",
            evidence=["e2"],
        ),
        deliver_ok("login.py"),
    )
    first = org.submit("dev 任务一", "通过", to="dev")
    org.wait_task(first, "failed")
    second = org.submit("dev 任务二", "通过", to="dev")
    org.wait_task(second, "succeeded")

    results = model.action_results("dev", "propose_evolution")
    assert len(results) == 10
    for rejected in results[:9]:
        assert rejected["ok"] is False
        assert rejected["error"] == "invalid_request"
        assert rejected["result"] is None
    assert results[9]["ok"] is True
    accepted = results[9]["result"]["proposal"]
    assert accepted["id"] == "p1"
    assert accepted["version"] == 1
    assert accepted["field"] == "habit"
    assert accepted["evidence"] == ["e2"]
    assert org.evolutions("dev") == [accepted]


def test_F_EVO_002_e_proposal_requires_unfinished_current_task(launch, model):
    org = launch()
    model.script("dev", turn("deliver", status="failure", reason="先沉淀经验"))
    first = org.submit("dev 任务", "通过", to="dev")
    org.wait_task(first, "failed")

    model.script(
        "dev",
        turn("propose_evolution", field="duty", content="没有任务时不能提案", evidence=["e1"]),
        turn("collab_respond", decision="accept", response="可以评审"),
        WAIT,
    )
    model.script(
        "pm",
        turn("collab_request", to="dev", ask="评审登录方案"),
        WAIT,
    )
    root = org.submit("交付登录功能", "可以登录", to="pm")
    org.wait_task(root, "running")
    wait_until(
        lambda: org.task(root)["collaborations"],
        lambda items: len(items) == 1 and items[0]["status"] == "accepted",
        what="pm 的协作请求被接受",
    )

    results = model.action_results("dev", "propose_evolution")
    assert len(results) == 1
    assert results[0]["ok"] is False
    assert results[0]["error"] == "invalid_state"
    assert org.evolutions("dev") == []


def test_F_EVO_002_f_llm_proposes_from_experience_id_in_context(spec, launch, llm):
    spec.roles["dev"]["model"] = "fake-dev"
    org = launch()

    llm.answer("fake-dev", reply("deliver", status="failure", reason="缺少错误处理", cost=1))
    first = org.submit("实现登录接口", "单测通过", to="dev")
    org.wait_task(first, "failed")

    llm.answer(
        "fake-dev",
        reply(
            "propose_evolution",
            field="habit",
            content="交付前运行测试",
            rationale="上次因错误处理失败",
            evidence=["e1"],
            cost=1,
        ),
        reply("deliver", status="success", artifact="login.py", cost=1),
    )
    second = org.submit("实现登录接口", "单测通过", to="dev")
    org.wait_task(second, "succeeded")

    requests = llm.requests_for("fake-dev")
    assert len(requests) == 3
    second_prompt = llm.prompt_text(requests[1])
    assert "历史经验：" in second_prompt
    assert "e1" in second_prompt
    assert first in second_prompt
    third_prompt = llm.prompt_text(requests[2])
    assert "propose_evolution" in third_prompt

    [proposal] = org.evolutions("dev")
    assert proposal["id"] == "p1"
    assert proposal["agent"] == "dev"
    assert proposal["version"] == 1
    assert proposal["field"] == "habit"
    assert proposal["content"] == "交付前运行测试"
    assert proposal["rationale"] == "上次因错误处理失败"
    assert proposal["evidence"] == ["e1"]
    assert proposal["status"] == "proposed"


def test_F_EVO_002_g_replay_and_compare_rebuild_the_same_proposals(
    api, launch, model, tmp_path
):
    org = launch()
    model.script(
        "dev",
        turn("deliver", status="failure", reason="测试未通过"),
        turn(
            "propose_evolution",
            field="duty",
            content="先写测试再实现",
            rationale="上次失败",
            evidence=["e1"],
        ),
        deliver_ok("login.py"),
    )
    first = org.submit("实现登录接口", "单测通过", to="dev")
    org.wait_task(first, "failed")
    second = org.submit("实现登录接口", "单测通过", to="dev")
    org.wait_task(second, "succeeded")

    expected = org.evolutions()
    assert [proposal["id"] for proposal in expected] == ["p1"]
    path = org.export_recording(tmp_path / "evo-proposal.rec")
    recorded = load_json(path)
    assert recorded["version"] == 1
    assert "evolutions" not in recorded

    replayed = api.replay(path, model=ScriptedModel())
    try:
        assert replayed.evolutions() == expected
        assert replayed.evolutions("dev") == expected
        assert replayed.evolutions("qa") == []
    finally:
        stop_org(replayed)

    assert api.compare(path)["changed"] is False
