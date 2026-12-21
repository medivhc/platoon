"""第 9 节 柔性协作（COLLAB）：F-COLLAB-002 按能力找人。

角色可以用可选 `capabilities` 声明能力标签；`collab_request {capability, ask}` 不指定对象，
系统按空闲程度与历史表现排序可用候选，把请求发给第一候选，并把候选顺序返回给发起方。
"""

from __future__ import annotations

import pytest

from tests.e2e.harness import (
    ERR_INVALID_ORG_SPEC,
    ERR_INVALID_RECORDING,
    ERR_INVALID_REQUEST,
    ERR_INVALID_STATE,
    ERR_NO_CAPABLE_AGENT,
    WAIT,
    ScriptedModel,
    expect_error,
    stop_org,
    turn,
    wait_until,
)
from tests.e2e.harness.timing import scaled
from tests.support import dump_json, load_json

pytestmark = pytest.mark.v2


def _deliver_ok(artifact: str = "artifact.py"):
    return turn("deliver", status="success", artifact=artifact)


@pytest.mark.feature("F-COLLAB-002")
def test_F_COLLAB_002_a_capability_request_selects_candidate_and_records_trace(launch, model, spec):
    spec.roles["dev"]["capabilities"] = ["review"]
    model.script(
        "pm",
        turn("collab_request", capability="review", ask="请评审接口"),
        WAIT,
        turn("deliver", status="success", artifact="login.py"),
    )
    model.script("dev", turn("collab_respond", decision="accept", response="通过"), WAIT)
    org = launch()
    root = org.submit("交付登录功能", "可以登录", to="pm")

    task = org.wait_task(root, "succeeded")
    [result] = model.action_results("pm", "collab_request")
    assert result["ok"] is True
    assert result["result"]["capability"] == "review"
    assert result["result"]["candidates"] == ["dev"]
    request = result["result"]["request"]
    assert request["id"] == "c1"
    assert request["from"] == "pm"
    assert request["to"] == "dev"
    assert request["ask"] == "请评审接口"
    assert request["status"] == "pending"

    assert task["assignee"] == "pm"
    assert task["children"] == []
    assert task["collaborations"] == [
        {
            "id": "c1",
            "task": root,
            "from": "pm",
            "to": "dev",
            "ask": "请评审接口",
            "status": "accepted",
            "response": "通过",
            "reason": None,
            "timeout_s": 30.0,
        }
    ]
    [requested] = model.observations("dev", "collab_requested")
    assert requested["request"]["to"] == "dev"
    assert model.observations("qa", "collab_requested") == []
    assert model.calls_for("qa") == []
    [answered] = model.observations("pm", "collab_answered")
    assert answered["request"]["status"] == "accepted"
    assert answered["task"]["collaborations"][-1]["to"] == "dev"


@pytest.mark.feature("F-COLLAB-002")
def test_F_COLLAB_002_b_idle_candidate_ranks_before_busy_candidate(launch, model, spec):
    spec.roles["dev"]["capabilities"] = ["review"]
    spec.roles["qa"]["capabilities"] = ["review"]
    model.script("dev", WAIT)
    model.script("qa", turn("collab_respond", decision="accept"), WAIT)
    model.script(
        "pm",
        turn("collab_request", capability="review", ask="评审方案"),
        WAIT,
        turn("deliver", status="success", artifact="root.txt"),
    )
    org = launch()

    dev_task = org.submit("dev 自己的任务", "继续执行", to="dev")
    org.wait_task(dev_task, "running")
    org.wait_agent("dev", "active")
    assert org.agents()["qa"]["state"] == "standby"

    root = org.submit("主任务", "可用", to="pm")
    task = org.wait_task(root, "succeeded")
    [result] = model.action_results("pm", "collab_request")
    assert result["ok"] is True
    assert result["result"]["candidates"] == ["qa", "dev"]
    assert result["result"]["request"]["to"] == "qa"
    assert task["collaborations"][0]["to"] == "qa"
    assert model.observations("dev", "collab_requested") == []
    [requested] = model.observations("qa", "collab_requested")
    assert requested["request"]["to"] == "qa"

    own = org.task(dev_task)
    assert own["state"] == "running"
    assert own["assignee"] == "dev"
    assert own["children"] == []
    assert own["collaborations"] == []


@pytest.mark.feature("F-COLLAB-002")
def test_F_COLLAB_002_c_more_successful_tasks_rank_higher(launch, model, spec):
    spec.roles["dev"]["capabilities"] = ["review"]
    spec.roles["qa"]["capabilities"] = ["review"]
    # qa 的角色名字典序在 dev 之后，必须靠更多成功任务数排到前面。
    model.script(
        "qa",
        _deliver_ok("q1.py"),
        _deliver_ok("q2.py"),
        turn("collab_respond", decision="accept"),
        WAIT,
    )
    model.script("dev", WAIT)
    model.script(
        "pm",
        turn("collab_request", capability="review", ask="评审"),
        WAIT,
        turn("deliver", status="success", artifact="main.py"),
    )
    org = launch()

    for index in range(2):
        task_id = org.submit(f"qa 历史任务 {index}", "成功", to="qa")
        org.wait_task(task_id, "succeeded")

    root = org.submit("主任务", "成功", to="pm")
    task = org.wait_task(root, "succeeded")
    [result] = model.action_results("pm", "collab_request")
    assert result["ok"] is True
    assert result["result"]["candidates"] == ["qa", "dev"]
    assert result["result"]["request"]["to"] == "qa"
    assert task["collaborations"][0]["to"] == "qa"
    assert model.observations("dev", "collab_requested") == []


@pytest.mark.feature("F-COLLAB-002")
def test_F_COLLAB_002_c_fewer_rejections_rank_higher(launch, model, spec):
    spec.roles["dev"]["capabilities"] = ["review"]
    spec.roles["qa"]["capabilities"] = ["review"]
    # dev 与 qa 成功数相同，但 dev 被累计打回 1 次；qa 名字靠后仍须排前。
    model.script(
        "pm",
        turn("delegate", to="dev", goal="历史任务", acceptance="合格"),
        WAIT,
        turn("reject", reason="再改一次"),
        WAIT,
        turn("accept"),
        turn("deliver", status="success", artifact="history.txt"),
        turn("collab_request", capability="review", ask="评审"),
        WAIT,
        turn("deliver", status="success", artifact="main.txt"),
    )
    model.script("dev", _deliver_ok("d1.py"), _deliver_ok("d2.py"), WAIT)
    model.script("qa", _deliver_ok("q1.py"), turn("collab_respond", decision="accept"), WAIT)
    org = launch()

    history = org.submit("历史根任务", "成功", to="pm")
    org.wait_task(history, "succeeded")
    [dev_child] = org.task(history)["children"]
    dev_history = org.task(dev_child)
    assert dev_history["state"] == "succeeded"
    assert dev_history["rejections"] == 1

    qa_task = org.submit("qa 历史任务", "成功", to="qa")
    org.wait_task(qa_task, "succeeded")

    root = org.submit("主任务", "成功", to="pm")
    task = org.wait_task(root, "succeeded")
    [result] = model.action_results("pm", "collab_request")
    assert result["ok"] is True
    assert result["result"]["candidates"] == ["qa", "dev"]
    assert result["result"]["request"]["to"] == "qa"
    assert task["collaborations"][0]["to"] == "qa"
    assert model.observations("dev", "collab_requested") == []


@pytest.mark.feature("F-COLLAB-002")
def test_F_COLLAB_002_c_fewer_failed_tasks_rank_higher(launch, model, spec):
    spec.roles["dev"]["capabilities"] = ["review"]
    spec.roles["qa"]["capabilities"] = ["review"]
    # dev 与 qa 成功数相同，但 dev 多 1 次失败任务；qa 名字靠后仍须排前。
    model.script(
        "dev",
        _deliver_ok("d1.py"),
        turn("deliver", status="failure", reason="测试挂了"),
        WAIT,
    )
    model.script("qa", _deliver_ok("q1.py"), turn("collab_respond", decision="accept"), WAIT)
    model.script(
        "pm",
        turn("collab_request", capability="review", ask="评审"),
        WAIT,
        turn("deliver", status="success", artifact="main.py"),
    )
    org = launch()

    dev_task = org.submit("dev 成功任务", "成功", to="dev")
    org.wait_task(dev_task, "succeeded")
    dev_fail = org.submit("dev 失败任务", "成功", to="dev")
    org.wait_task(dev_fail, "failed")
    qa_task = org.submit("qa 成功任务", "成功", to="qa")
    org.wait_task(qa_task, "succeeded")

    root = org.submit("主任务", "成功", to="pm")
    task = org.wait_task(root, "succeeded")
    [result] = model.action_results("pm", "collab_request")
    assert result["ok"] is True
    assert result["result"]["candidates"] == ["qa", "dev"]
    assert result["result"]["request"]["to"] == "qa"
    assert task["collaborations"][0]["to"] == "qa"
    assert model.observations("dev", "collab_requested") == []


@pytest.mark.feature("F-COLLAB-002")
def test_F_COLLAB_002_c_role_name_breaks_ties_deterministically(launch, model, spec):
    # 故意让 qa 比 dev 先声明，确认平局按角色名升序而不是声明顺序。
    reordered = {
        "pm": spec.roles["pm"],
        "qa": spec.roles["qa"],
        "dev": spec.roles["dev"],
    }
    spec.roles.clear()
    spec.roles.update(reordered)
    spec.roles["dev"]["capabilities"] = ["review"]
    spec.roles["qa"]["capabilities"] = ["review"]
    model.script(
        "pm",
        turn("collab_request", capability="review", ask="评审"),
        WAIT,
        turn("deliver", status="success", artifact="main.py"),
    )
    model.script("dev", turn("collab_respond", decision="accept"), WAIT)
    model.script("qa", WAIT)
    org = launch()

    root = org.submit("主任务", "成功", to="pm")
    task = org.wait_task(root, "succeeded")
    [result] = model.action_results("pm", "collab_request")
    assert result["ok"] is True
    assert result["result"]["candidates"] == ["dev", "qa"]
    assert result["result"]["request"]["to"] == "dev"
    assert task["collaborations"][0]["to"] == "dev"
    assert model.observations("qa", "collab_requested") == []


@pytest.mark.feature("F-COLLAB-002")
def test_F_COLLAB_002_d_suspended_candidate_is_excluded(launch, model, spec):
    spec.roles["dev"]["capabilities"] = ["review"]
    spec.roles["qa"]["capabilities"] = ["review"]
    bad = turn("call_tool", tool="run_tests")
    model.script("dev", bad, bad, bad)
    model.script("qa", turn("collab_respond", decision="accept"), WAIT)
    model.script(
        "pm",
        turn("collab_request", capability="review", ask="评审"),
        WAIT,
        turn("deliver", status="success", artifact="main.py"),
    )
    org = launch()

    dev_task = org.submit("违规任务", "不应继续", to="dev")
    org.wait_agent("dev", "suspended")
    org.wait_task(dev_task, "failed")

    root = org.submit("主任务", "成功", to="pm")
    task = org.wait_task(root, "succeeded")
    [result] = model.action_results("pm", "collab_request")
    assert result["ok"] is True
    assert result["result"]["candidates"] == ["qa"]
    assert result["result"]["request"]["to"] == "qa"
    assert task["collaborations"][0]["to"] == "qa"
    assert org.agents()["dev"]["state"] == "suspended"
    assert model.observations("dev", "collab_requested") == []
    assert len(model.observations("qa", "collab_requested")) == 1


@pytest.mark.feature("F-COLLAB-002")
def test_F_COLLAB_002_d_lost_candidate_is_excluded(launch, model, spec):
    spec.roles["dev"]["capabilities"] = ["review"]
    spec.roles["qa"]["capabilities"] = ["review"]
    model.script("dev", turn("hang"))
    model.script("qa", turn("collab_respond", decision="accept"), WAIT)
    model.script(
        "pm",
        turn("collab_request", capability="review", ask="评审"),
        WAIT,
        turn("deliver", status="success", artifact="main.py"),
    )
    org = launch(spec.with_supervision(heartbeat_timeout_s=scaled(0.1)))

    dev_task = org.submit("失联任务", "不应继续", to="dev")
    org.wait_task(dev_task, "failed", timeout=5.0)
    wait_until(
        lambda: org.supervisor()["events"],
        lambda events: any(e["kind"] == "agent_lost" and e["agent"] == "dev" for e in events),
        what="监督者把 dev 标记为失联",
    )

    root = org.submit("主任务", "成功", to="pm")
    task = org.wait_task(root, "succeeded")
    [result] = model.action_results("pm", "collab_request")
    assert result["ok"] is True
    assert result["result"]["candidates"] == ["qa"]
    assert result["result"]["request"]["to"] == "qa"
    assert task["collaborations"][0]["to"] == "qa"
    assert model.observations("dev", "collab_requested") == []
    assert len(model.observations("qa", "collab_requested")) == 1


@pytest.mark.feature("F-COLLAB-002")
def test_F_COLLAB_002_d_invalid_or_uncapable_requests_have_no_side_effects(launch, model, spec):
    spec.roles["dev"]["capabilities"] = ["review"]
    model.script(
        "pm",
        turn("collab_request", capability="nope", ask="没人会"),
        turn("collab_request", capability="", ask="空能力"),
        turn("collab_request", capability=123, ask="非字符串能力"),
        turn("collab_request", to="dev", capability="review", ask="同时指定"),
        turn("collab_request", capability="review", ask="   "),
        turn("collab_request", ask="两个都没指定"),
        turn("collab_request", capability="review", ask="请评审"),
        WAIT,
        turn("deliver", status="success", artifact="main.py"),
    )
    model.script(
        "dev",
        turn("collab_request", capability="review", ask="没有当前任务"),
        turn("collab_respond", decision="accept", response="可以"),
        WAIT,
    )
    org = launch()
    root = org.submit("主任务", "成功", to="pm")
    task = org.wait_task(root, "succeeded")

    results = model.action_results("pm", "collab_request")
    assert [(item["ok"], item["error"]) for item in results] == [
        (False, ERR_NO_CAPABLE_AGENT),
        (False, ERR_INVALID_REQUEST),
        (False, ERR_INVALID_REQUEST),
        (False, ERR_INVALID_REQUEST),
        (False, ERR_INVALID_REQUEST),
        (False, ERR_INVALID_REQUEST),
        (True, None),
    ]
    assert results[-1]["result"]["candidates"] == ["dev"]
    [dev_result] = model.action_results("dev", "collab_request")
    assert dev_result["ok"] is False
    assert dev_result["error"] == ERR_INVALID_STATE

    assert len(task["collaborations"]) == 1
    assert task["collaborations"][0]["id"] == "c1"
    assert task["collaborations"][0]["to"] == "dev"
    assert task["collaborations"][0]["status"] == "accepted"
    assert len(model.observations("dev", "collab_requested")) == 1
    assert model.observations("qa", "collab_requested") == []


@pytest.mark.parametrize(
    "value",
    [
        "review",
        123,
        None,
        {"review": True},
        [""],
        ["   "],
        ["review", ""],
        ["review", 123],
        ["review", None],
    ],
)
@pytest.mark.feature("F-COLLAB-002")
def test_F_COLLAB_002_e_invalid_capabilities_are_rejected(api, model, spec, record_dir, tmp_path, value):
    spec.roles["dev"]["capabilities"] = value
    path = spec.write(tmp_path / "org.yaml")
    err = expect_error(
        lambda: api.launch(path, model=model, record_dir=record_dir),
        ERR_INVALID_ORG_SPEC,
    )
    assert err.location == "roles.dev.capabilities"


@pytest.mark.feature("F-COLLAB-002")
def test_F_COLLAB_002_e_roles_without_capabilities_are_not_candidates(launch, model, spec):
    spec.roles["qa"]["capabilities"] = []
    model.script(
        "pm",
        turn("collab_request", capability="review", ask="评审"),
        turn("deliver", status="success", artifact="main.py"),
    )
    org = launch()
    root = org.submit("主任务", "成功", to="pm")
    task = org.wait_task(root, "succeeded")

    [result] = model.action_results("pm", "collab_request")
    assert result["ok"] is False
    assert result["error"] == ERR_NO_CAPABLE_AGENT
    assert task["collaborations"] == []
    assert model.observations("dev", "collab_requested") == []
    assert model.observations("qa", "collab_requested") == []


@pytest.mark.feature("F-COLLAB-002")
def test_F_COLLAB_002_f_recording_keeps_capabilities_and_replays_deterministically(
    api, launch, model, spec, tmp_path
):
    spec.roles["dev"]["capabilities"] = ["review"]
    spec.roles["qa"]["capabilities"] = ["review"]
    model.script(
        "pm",
        turn("collab_request", capability="review", ask="请评审"),
        WAIT,
        turn("deliver", status="success", artifact="main.py"),
    )
    model.script("dev", turn("collab_respond", decision="accept", response="好"), WAIT)
    org = launch()
    root = org.submit("主任务", "成功", to="pm")
    org.wait_task(root, "succeeded")
    path = org.export_recording(tmp_path / "capability.rec")

    recorded = load_json(path)
    assert recorded["org"]["roles"]["dev"]["capabilities"] == ["review"]
    assert recorded["org"]["roles"]["qa"]["capabilities"] == ["review"]
    assert "capabilities" not in recorded["org"]["roles"]["pm"]
    recorded_task = recorded["tasks"][root]
    assert recorded_task["collaborations"][0]["to"] == "dev"

    replayed = api.replay(path, model=ScriptedModel())
    try:
        task = replayed.task(root)
        assert task["state"] == "succeeded"
        assert task["collaborations"] == recorded_task["collaborations"]
    finally:
        stop_org(replayed)
    assert api.compare(path)["changed"] is False


@pytest.mark.feature("F-COLLAB-002")
def test_F_COLLAB_002_f_old_recording_without_capabilities_still_replays(
    api, launch, model, spec, tmp_path
):
    spec.roles["qa"]["capabilities"] = ["review"]
    model.script(
        "pm",
        turn("collab_request", to="dev", ask="请评审"),
        WAIT,
        turn("deliver", status="success", artifact="main.py"),
    )
    model.script("dev", turn("collab_respond", decision="accept"), WAIT)
    org = launch()
    root = org.submit("主任务", "成功", to="pm")
    org.wait_task(root, "succeeded")
    path = org.export_recording(tmp_path / "base.rec")

    def strip(value):
        if isinstance(value, dict):
            return {key: strip(item) for key, item in value.items() if key != "capabilities"}
        if isinstance(value, list):
            return [strip(item) for item in value]
        return value

    old_path = tmp_path / "old.rec"
    dump_json(old_path, strip(load_json(path)))
    recorded = api.load_recording(old_path)
    assert "capabilities" not in recorded["org"]["roles"]["qa"]

    replayed = api.replay(old_path, model=ScriptedModel())
    try:
        assert replayed.task(root)["collaborations"] == recorded["tasks"][root]["collaborations"]
    finally:
        stop_org(replayed)
    assert api.compare(old_path)["changed"] is False


@pytest.mark.feature("F-COLLAB-002")
def test_F_COLLAB_002_f_malformed_capabilities_in_recording_are_rejected(
    api, launch, model, spec, tmp_path
):
    model.script("pm", WAIT)
    org = launch()
    root = org.submit("待校验任务", "验收", to="pm")
    org.wait_task(root, "running")
    base = org.export_recording(tmp_path / "base.rec")

    data = load_json(base)
    data["org"]["roles"]["dev"]["capabilities"] = ["review", ""]
    path = tmp_path / "bad-capabilities.rec"
    dump_json(path, data)
    expect_error(lambda: api.replay(path, model=ScriptedModel()), ERR_INVALID_RECORDING)
