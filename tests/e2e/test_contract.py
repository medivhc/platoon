"""harness 契约接口的回归契约测试（ORG / REC / AGENT / SUP / COMM / API）。

这里只钉住 ``tests/e2e/harness/harness.py`` 里 `OrgHandle` / `PlatoonAPI`
声明的外部可见形状：字段集合、类型与错误码。产品和测试基础设施重构时，只要
契约不变，这些用例就不应该失败；反过来，任何悄悄改字段名、少返回一个键、把
错误码换掉的改动都会在这里先亮红灯。

用例刻意不复用业务断言（例如任务是否成功、预算是否耗尽），只校验"接口长什么样"。
"""

from __future__ import annotations

import json

import pytest

from tests.e2e.conftest import WORKSPACE_TEST
from tests.e2e.flows import ACCEPT, GOAL, delegate_to_dev, deliver_ok
from tests.e2e.harness import (
    ERR_INVALID_ORG_SPEC,
    ERR_INVALID_RECORDING,
    ERR_KB_NOT_FOUND,
    ERR_MODEL_UNAVAILABLE,
    LIFE_STATES,
    SUPERVISOR_STATES,
    TASK_STATES,
    WAIT,
    ScriptedModel,
    expect_error,
    stop_org,
    turn,
    wait_until,
)

# OrgHandle.task() 文档里列出的字段，顺序无关。
TASK_FIELDS = {
    "id",
    "state",
    "issuer",
    "assignee",
    "goal",
    "acceptance",
    "priority",
    "deadline",
    "progress",
    "result",
    "failure_reason",
    "rejections",
    "children",
    "collaborations",
}

# OrgHandle.agents() 每个条目的字段。
AGENT_FIELDS = {"role", "reports_to", "state", "model", "duty"}

# 树节点（根节点没有 state）。
TREE_NODE_FIELDS = {"name", "state", "children"}
TREE_ROOT_FIELDS = {"name", "children"}

# OrgHandle.supervisor() 的顶层字段与事件字段（事件可以带可选的 reason）。
SUPERVISOR_FIELDS = {"state", "reason", "task", "events"}
SUPERVISOR_EVENT_FIELDS = {"kind", "agent", "task"}

# OrgHandle.usage() 的字段（agent 与组织总计共用同一形状）。
USAGE_FIELDS = {
    "used",
    "limit",
    "remaining",
    "model_calls",
    "model_cost",
    "spend",
    "utilization",
}

# OrgHandle.experiences() 每个条目的字段（F-EVO-001）。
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
EXPERIENCE_KINDS = {"success", "rejection", "failure"}

# OrgHandle.evolutions() 每个条目的字段（F-EVO-002）。
EVOLUTION_FIELDS = {
    "id",
    "agent",
    "version",
    "field",
    "content",
    "rationale",
    "evidence",
    "status",
}
EVOLUTION_TARGETS = {"duty", "habit"}
EVOLUTION_STATUSES = {"proposed"}


def _run_minimal_loop(launch, model):
    """pm 委派 → dev 交付 → pm 验收并交付给人类，产生消息/任务事件/模型调用。"""
    model.script(
        "pm",
        turn("delegate", to="dev", goal=GOAL, acceptance=ACCEPT),
        WAIT,
        turn("accept"),
        turn("deliver", status="success", artifact="release-1"),
    )
    model.script("dev", deliver_ok("login.py"))
    org = launch()
    root = org.submit("交付登录功能", "可以登录", to="pm")
    org.wait_task(root, "succeeded")
    return org, root


def _assert_agent_entry(name, entry):
    assert set(entry) == AGENT_FIELDS, f"{name} 的 agent 条目字段漂移：{sorted(entry)}"
    assert entry["role"] == name
    assert entry["reports_to"] is None or isinstance(entry["reports_to"], str)
    assert entry["state"] in LIFE_STATES, f"{name} 的生命周期状态不在契约里：{entry['state']!r}"
    assert isinstance(entry["model"], str)
    assert entry["duty"] is None or isinstance(entry["duty"], str)


def _assert_tree_node(node, agents):
    assert set(node) == TREE_NODE_FIELDS, f"树节点字段漂移：{sorted(node)}"
    assert node["name"] in agents, f"树里出现了 agents() 没有的角色：{node['name']!r}"
    assert node["state"] == agents[node["name"]]["state"], "树里的状态与 agents() 不一致"
    assert isinstance(node["children"], list)
    for child in node["children"]:
        _assert_tree_node(child, agents)


def _assert_supervisor(snapshot):
    assert set(snapshot) == SUPERVISOR_FIELDS, f"监督者快照字段漂移：{sorted(snapshot)}"
    assert snapshot["state"] in SUPERVISOR_STATES, f"未知监督状态：{snapshot['state']!r}"
    assert snapshot["reason"] is None or isinstance(snapshot["reason"], str)
    assert snapshot["task"] is None or isinstance(snapshot["task"], str)
    assert isinstance(snapshot["events"], list)
    for event in snapshot["events"]:
        assert set(event) >= SUPERVISOR_EVENT_FIELDS, f"监督事件字段漂移：{sorted(event)}"
        assert isinstance(event["kind"], str)
        assert event["agent"] is None or isinstance(event["agent"], str)
        assert event["task"] is None or isinstance(event["task"], str)
        if "reason" in event:
            assert isinstance(event["reason"], str)


def _reject_three_times(org, model):
    """dev 交付 3 次、pm 打回 3 次，把任务推进到 awaiting_human。"""
    reject = turn("reject", reason="还是不行")
    _, child = delegate_to_dev(
        org,
        model,
        dev=[deliver_ok(), deliver_ok(), deliver_ok()],
        pm_after=[reject, reject, reject],
    )
    return org.wait_task(child["id"], "awaiting_human")


# ---------------------------------------------------------------- ORG ----
@pytest.mark.mvp
@pytest.mark.feature("F-ORG-001")
def test_contract_org_agents_entries_have_exactly_the_documented_fields(launch):
    org = launch()
    agents = org.agents()

    assert isinstance(agents, dict)
    assert set(agents) == {"pm", "dev", "qa"}
    for name, entry in agents.items():
        _assert_agent_entry(name, entry)
        assert entry["state"] == "standby", "启动后角色应处于 standby"

    assert agents["pm"]["reports_to"] is None
    assert agents["dev"]["reports_to"] == "pm"
    assert agents["dev"]["model"] == "scripted"
    assert agents["qa"]["duty"] is None


@pytest.mark.mvp
@pytest.mark.feature("F-ORG-003")
def test_contract_org_tree_mirrors_agents_and_stays_structural(launch):
    org = launch()
    agents = org.agents()
    tree = org.tree()

    assert set(tree) == TREE_ROOT_FIELDS, f"树根字段漂移：{sorted(tree)}"
    assert tree["name"] == "human"
    assert isinstance(tree["children"], list)

    for child in tree["children"]:
        _assert_tree_node(child, agents)

    [pm] = tree["children"]
    assert pm["name"] == "pm"
    assert {c["name"] for c in pm["children"]} == {"dev", "qa"}
    # 每个声明的角色都出现在树里，且只出现一次。
    names = []

    def _collect(node):
        names.append(node["name"])
        for child in node["children"]:
            _collect(child)

    for child in tree["children"]:
        _collect(child)
    assert sorted(names) == sorted(agents)


@pytest.mark.mvp
@pytest.mark.feature("F-TASK-007")
def test_contract_org_task_snapshot_has_exactly_the_documented_fields(launch):
    org = launch()
    tid = org.submit("交付登录功能", "可以登录", to="pm")
    org.wait_task(tid, "accepted", "running")

    task = org.task(tid)
    assert set(task) == TASK_FIELDS, f"任务快照字段漂移：{sorted(task)}"
    assert task["id"] == tid
    assert task["state"] in TASK_STATES
    assert task["issuer"] == "human"
    assert task["assignee"] == "pm"
    assert task["goal"] == "交付登录功能"
    assert task["acceptance"] == "可以登录"
    assert task["priority"] == 0
    assert task["deadline"] is None
    assert isinstance(task["progress"], list)
    assert task["result"] is None
    assert task["failure_reason"] is None
    assert task["rejections"] == 0
    assert isinstance(task["children"], list)
    assert task["collaborations"] == []


@pytest.mark.mvp
@pytest.mark.feature("F-TASK-007")
def test_contract_org_unknown_lookups_raise_stable_error_codes(launch):
    org = launch()
    # 未定义的任务/角色是对外稳定错误码，而不是 KeyError 之类的实现细节。
    expect_error(lambda: org.task("t-does-not-exist"), "unknown_task")
    expect_error(lambda: org.budget("nobody"), "unknown_agent")
    expect_error(lambda: org.usage("nobody"), "unknown_agent")


# ---------------------------------------------------------------- SUP ----
@pytest.mark.mvp
@pytest.mark.feature("F-SUP-005")
def test_contract_org_supervisor_snapshot_has_the_documented_shape(launch, model):
    org = launch()
    _assert_supervisor(org.supervisor())
    assert org.supervisor()["state"] == "normal"
    assert org.supervisor()["events"] == []

    task = _reject_three_times(org, model)
    snapshot = org.wait_supervisor("awaiting_human")
    _assert_supervisor(snapshot)
    assert snapshot["task"] == task["id"]
    assert isinstance(snapshot["reason"], str)
    assert snapshot["reason"]
    # 等待人工接管会留下一条可解释的事件，事件里的任务必须指回原任务。
    assert any(event["task"] == task["id"] for event in snapshot["events"])


@pytest.mark.mvp
@pytest.mark.feature("F-SUP-003")
def test_contract_org_takeover_reports_stable_error_codes(launch, model):
    org = launch()
    task = _reject_three_times(org, model)

    org.takeover(task["id"], "deliver", {"artifact": "human_login.py"})
    done = org.wait_task(task["id"], "succeeded")
    assert done["result"] == {"artifact": "human_login.py"}

    expect_error(lambda: org.takeover(task["id"], "cancel"), "task_already_ended")
    expect_error(lambda: org.takeover("t-does-not-exist", "cancel"), "unknown_task")


@pytest.mark.mvp
@pytest.mark.feature("F-SUP-004")
def test_contract_org_violations_returns_an_integer_for_known_agents(launch):
    org = launch()
    for agent in org.agents():
        count = org.violations(agent)
        assert isinstance(count, int)
        assert not isinstance(count, bool)
        assert count == 0


# --------------------------------------------------------------- COMM ----
@pytest.mark.mvp
@pytest.mark.feature("F-COMM-001")
def test_contract_org_publish_and_received_have_the_documented_shape(launch):
    org = launch()
    org.publish("org/eng/dev/build", {"ok": True, "n": 1})

    [message] = wait_until(
        lambda: org.received("dev"),
        lambda messages: len(messages) == 1,
        what="dev 收到一条频道消息",
    )
    assert set(message) == {"channel", "body"}
    assert message["channel"] == "org/eng/dev/build"
    assert message["body"] == {"ok": True, "n": 1}
    # 未订阅的 agent 仍然返回列表，而不是抛错或返回 None。
    assert org.received("qa") == []


@pytest.mark.mvp
@pytest.mark.feature("F-STATE-001")
def test_contract_org_kb_get_shape_and_missing_key_error(launch):
    org = launch()
    kb = org.kb_get("policy/code-style")

    assert set(kb) == {"value", "version", "owner"}
    assert isinstance(kb["version"], int)
    assert isinstance(kb["owner"], str)
    assert isinstance(kb["value"], (str, int, float, bool, dict, list)) or kb["value"] is None

    err = expect_error(lambda: org.kb_get("policy/missing"), ERR_KB_NOT_FOUND)
    assert isinstance(err.reason, str)
    assert "policy/missing" in err.reason


@pytest.mark.mvp
@pytest.mark.feature("F-TASK-006")
def test_contract_org_cancel_reports_stable_error_codes(launch, model):
    org, root = _run_minimal_loop(launch, model)

    expect_error(lambda: org.cancel(root), "task_already_ended")
    expect_error(lambda: org.cancel("t-does-not-exist"), "unknown_task")


@pytest.mark.later
@pytest.mark.feature("F-EVO-001")
def test_contract_org_experiences_have_the_documented_shape(launch, model):
    org = launch()
    assert org.experiences() == []
    for name in org.agents():
        assert org.experiences(name) == []
    expect_error(lambda: org.experiences("nobody"), "unknown_agent")

    model.script("dev", turn("deliver", status="failure", reason="缺少错误处理"))
    tid = org.submit("实现登录接口", "单测全部通过", to="dev")
    org.wait_task(tid, "failed")

    entries = org.experiences("dev")
    assert len(entries) == 1
    entry = entries[0]
    assert set(entry) == EXPERIENCE_FIELDS, f"经验条目字段漂移：{sorted(entry)}"
    assert entry["id"] == "e1"
    assert entry["agent"] == "dev"
    assert entry["task"] == tid
    assert entry["kind"] in EXPERIENCE_KINDS
    assert entry["goal"] == "实现登录接口"
    assert entry["acceptance"] == "单测全部通过"
    assert entry["reason"] == "缺少错误处理"
    assert isinstance(entry["summary"], str) and entry["summary"]
    assert org.experiences("pm") == []
    assert org.experiences() == [entry]


@pytest.mark.later
@pytest.mark.feature("F-EVO-002")
def test_contract_org_evolutions_have_the_documented_shape(launch, model):
    org = launch()
    assert org.evolutions() == []
    for name in org.agents():
        assert org.evolutions(name) == []
    expect_error(lambda: org.evolutions("nobody"), "unknown_agent")

    model.script(
        "dev",
        turn("deliver", status="failure", reason="缺少错误处理"),
        turn("propose_evolution", field="duty", content="先写测试再实现", evidence=["e1"]),
        deliver_ok("login.py"),
    )
    first = org.submit("实现登录接口", "单测全部通过", to="dev")
    org.wait_task(first, "failed")
    second = org.submit("实现登录接口", "单测全部通过", to="dev")
    org.wait_task(second, "succeeded")

    [proposal] = org.evolutions("dev")
    assert set(proposal) == EVOLUTION_FIELDS, f"提案条目字段漂移：{sorted(proposal)}"
    assert proposal["id"] == "p1"
    assert proposal["agent"] == "dev"
    assert proposal["version"] == 1
    assert proposal["field"] in EVOLUTION_TARGETS
    assert proposal["content"] == "先写测试再实现"
    assert proposal["rationale"] is None
    assert proposal["evidence"] == ["e1"]
    assert proposal["status"] in EVOLUTION_STATUSES
    assert org.evolutions("pm") == []
    assert org.evolutions() == [proposal]


# ---------------------------------------------------------------- REC ----
@pytest.mark.mvp
@pytest.mark.feature("F-REC-001")
def test_contract_recording_document_exposes_the_documented_lists(api, launch, model, tmp_path):
    org, root = _run_minimal_loop(launch, model)
    target = tmp_path / "run.rec"
    exported = org.export_recording(target)

    assert exported == target
    assert target.exists(), "export_recording 返回了路径但文件不存在"
    # 文件本身必须是可独立读取的 JSON 对象。
    raw = json.loads(target.read_text(encoding="utf-8"))
    assert isinstance(raw, dict)

    rec = api.load_recording(target)
    assert isinstance(rec, dict)
    for key in ("messages", "task_events", "model_calls", "human_actions"):
        assert key in rec, f"录制缺少契约要求的列表 {key}"
        assert isinstance(rec[key], list), f"{key} 必须是列表"
    assert isinstance(rec["version"], int)
    assert (root, "succeeded") in {(e["task"], e["state"]) for e in rec["task_events"]}

    # 人类操作条目只需要稳定的最小字段；actor 是可选的成员身份。
    assert rec["human_actions"], "闭环里没有录到人类操作"
    for action in rec["human_actions"]:
        assert {"action", "payload", "after_seq"} <= set(action)
        assert isinstance(action["action"], str)
        assert isinstance(action["payload"], dict)
        assert isinstance(action["after_seq"], int)
        assert not isinstance(action["after_seq"], bool)
        if "actor" in action:
            assert isinstance(action["actor"], str)


@pytest.mark.mvp
@pytest.mark.feature("F-REC-001")
def test_contract_recording_elements_have_the_documented_shapes(api, launch, model, tmp_path):
    org, _ = _run_minimal_loop(launch, model)
    path = org.export_recording(tmp_path / "run.rec")
    rec = api.load_recording(path)

    assert rec["messages"], "闭环里没有录到消息"
    for message in rec["messages"]:
        assert set(message) == {"source", "target", "event", "task", "payload"}
        assert isinstance(message["source"], str)
        assert isinstance(message["target"], str)
        assert isinstance(message["event"], str)
        assert message["task"] is None or isinstance(message["task"], str)
        assert message["payload"] is None or isinstance(message["payload"], dict)

    for event in rec["task_events"]:
        assert set(event) == {"task", "state"}
        assert isinstance(event["task"], str)
        assert event["state"] in TASK_STATES

    assert rec["model_calls"], "闭环里没有录到模型调用"
    for call in rec["model_calls"]:
        assert {"role", "observation", "turn"} <= set(call), f"model_calls 条目字段漂移：{sorted(call)}"
        assert isinstance(call["role"], str)
        assert isinstance(call["observation"], dict)
        assert call["turn"] is None or isinstance(call["turn"], dict)
        if "invalid" in call:
            assert isinstance(call["invalid"], bool)
        if call.get("cost") is not None:
            assert isinstance(call["cost"], int)


@pytest.mark.mvp
@pytest.mark.feature("F-REC-002")
def test_contract_replay_handle_exposes_the_same_org_contract(api, launch, model, tmp_path):
    org, root = _run_minimal_loop(launch, model)
    path = org.export_recording(tmp_path / "run.rec")

    replayed = api.replay(path, model=ScriptedModel())
    try:
        agents = replayed.agents()
        assert set(agents) == {"pm", "dev", "qa"}
        for name, entry in agents.items():
            _assert_agent_entry(name, entry)

        tree = replayed.tree()
        assert set(tree) == TREE_ROOT_FIELDS
        assert tree["name"] == "human"
        for child in tree["children"]:
            _assert_tree_node(child, agents)

        task = replayed.task(root)
        assert set(task) == TASK_FIELDS, f"回放任务快照字段漂移：{sorted(task)}"
        assert task["id"] == root
        assert task["state"] == "succeeded"
    finally:
        stop_org(replayed)


@pytest.mark.v2
@pytest.mark.feature("F-REC-003")
def test_contract_compare_result_has_the_documented_shape(api, launch, model, tmp_path):
    org, root = _run_minimal_loop(launch, model)
    path = org.export_recording(tmp_path / "run.rec")

    result = api.compare(path)

    assert set(result) == {"org", "baseline", "candidate", "differences", "changed", "human_actions"}
    assert result["org"] == "mvp"
    assert isinstance(result["changed"], bool)
    assert isinstance(result["differences"], list)

    for side in ("baseline", "candidate"):
        metrics = result[side]
        assert set(metrics) == {"tasks", "budget", "model_calls"}
        assert set(metrics["model_calls"]) == {"total", "by_role"}
        assert isinstance(metrics["model_calls"]["total"], int)
        assert isinstance(metrics["model_calls"]["by_role"], dict)
        assert set(metrics["budget"]) == {"agents", "total"}
        assert set(metrics["budget"]["total"]) == {"used", "limit"}
        for ledger in metrics["budget"]["agents"].values():
            assert set(ledger) == {"used", "limit"}
        assert isinstance(metrics["tasks"], dict)
    # 基线来自录制里的任务快照，不依赖候选回放是否已到达静止点。
    assert set(result["baseline"]["tasks"][root]) == {
        "state",
        "rejections",
        "result",
        "failure_reason",
    }

    assert set(result["human_actions"]) == {"recorded", "applied"}
    assert isinstance(result["human_actions"]["recorded"], int)
    assert isinstance(result["human_actions"]["applied"], int)


# -------------------------------------------------------------- AGENT ----
def _tool(name, **args):
    return turn("call_tool", tool=name, args=args)


@pytest.mark.mvp
@pytest.mark.feature("F-AGENT-006")
def test_contract_agent_successful_tool_result_has_the_documented_shape(spec, workspace, launch, model):
    spec.with_workspace(str(workspace), WORKSPACE_TEST)
    org = launch()
    delegate_to_dev(
        org,
        model,
        dev=[_tool("write_file", path="ok.txt", content="yes"), _tool("read_file", path="ok.txt")],
    )

    write, read = wait_until(
        lambda: model.action_results("dev", "call_tool"),
        lambda r: len(r) == 2,
        what="两次工具调用结果",
    )
    for result in (write, read):
        assert set(result) == {"event", "action", "ok", "result", "error"}
        assert result["event"] == "action_result"
        assert result["action"] == "call_tool"
        assert result["ok"] is True
        assert result["error"] is None
        assert isinstance(result["result"], dict)
    assert isinstance(read["result"]["content"], str)
    assert org.violations("dev") == 0


@pytest.mark.mvp
@pytest.mark.feature("F-AGENT-004")
def test_contract_agent_blocked_tool_result_reports_a_contract_error(spec, workspace, launch, model):
    spec.with_workspace(str(workspace), WORKSPACE_TEST)
    org = launch()
    delegate_to_dev(org, model, dev=[_tool("write_file", path="../escape.txt", content="x")])

    [result] = wait_until(
        lambda: model.action_results("dev", "call_tool"),
        lambda r: len(r) == 1,
        what="工具调用结果",
    )
    assert set(result) == {"event", "action", "ok", "result", "error"}
    assert result["ok"] is False
    assert result["result"] is None
    assert result["error"] == "outside_workspace"
    assert isinstance(org.violations("dev"), int)
    assert org.violations("dev") == 1


@pytest.mark.mvp
@pytest.mark.feature("F-AGENT-009")
def test_contract_agent_budget_and_usage_have_the_documented_shape(spec, launch, model):
    spec.roles["dev"]["budget"] = 50
    org = launch()
    _, child = delegate_to_dev(
        org,
        model,
        dev=[turn("spend", amount=5), deliver_ok()],
        pm_after=[turn("accept")],
    )
    org.wait_task(child["id"], "succeeded")

    ledger = org.budget("dev")
    assert set(ledger) == {"used", "limit"}
    assert ledger == {"used": 5, "limit": 50}

    total = org.budget()
    assert set(total) == {"used", "limit"}
    assert total["used"] >= 5
    assert total["limit"] >= 50

    detail = org.usage("dev")
    assert set(detail) == USAGE_FIELDS
    assert detail["used"] == 5
    assert detail["limit"] == 50
    assert detail["remaining"] == 45
    assert detail["spend"] == 5
    assert isinstance(detail["model_calls"], int)
    assert isinstance(detail["model_cost"], int)
    assert isinstance(detail["utilization"], float)

    total_usage = org.usage()
    assert set(total_usage) == USAGE_FIELDS
    assert total_usage["used"] >= 5
    assert total_usage["limit"] >= 50
    assert isinstance(total_usage["remaining"], int)
    assert isinstance(total_usage["model_calls"], int)
    assert isinstance(total_usage["model_cost"], int)
    assert isinstance(total_usage["spend"], int)
    assert isinstance(total_usage["utilization"], float)


# ---------------------------------------------------------------- API ----
@pytest.mark.mvp
@pytest.mark.feature("F-ORG-002")
def test_contract_api_launch_reports_invalid_spec_location_and_reason(api, spec, model, record_dir, tmp_path):
    spec.roles["dev"]["reports_to"] = "ghost"
    path = spec.write(tmp_path / "bad-org.yaml")

    err = expect_error(
        lambda: api.launch(path, model=model, record_dir=record_dir),
        ERR_INVALID_ORG_SPEC,
    )
    assert isinstance(err.location, str)
    assert err.location
    assert isinstance(err.reason, str)
    assert "ghost" in err.reason


@pytest.mark.mvp
@pytest.mark.feature("F-AGENT-001")
def test_contract_api_launch_reports_unavailable_model(api, spec, llm, model, record_dir, tmp_path):
    spec.roles["qa"]["model"] = "gpt-x"
    llm.unavailable("gpt-x")
    path = spec.write(tmp_path / "org.yaml")

    err = expect_error(
        lambda: api.launch(path, model=model, llm=llm, record_dir=record_dir),
        ERR_MODEL_UNAVAILABLE,
    )
    assert isinstance(err.reason, str)
    assert "gpt-x" in err.reason


@pytest.mark.mvp
@pytest.mark.feature("F-REC-001")
def test_contract_api_load_recording_rejects_malformed_documents(api, tmp_path):
    corrupt = tmp_path / "corrupt.rec"
    corrupt.write_text("{not json", encoding="utf-8")
    err = expect_error(lambda: api.load_recording(corrupt), ERR_INVALID_RECORDING)
    assert isinstance(err.reason, str)
    assert err.reason

    incomplete = tmp_path / "incomplete.rec"
    incomplete.write_text('{"messages": [], "task_events": [], "model_calls": []}', encoding="utf-8")
    err = expect_error(lambda: api.load_recording(incomplete), ERR_INVALID_RECORDING)
    assert "version" in (err.reason or "")
