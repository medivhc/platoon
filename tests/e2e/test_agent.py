"""第 13 节 Agent 运行时（AGENT）

dev 使用替身大模型 fake-dev（以文本应答），pm、qa 仍由脚本驱动。
"""

from __future__ import annotations

import subprocess

import pytest

from platoon.platforms import split_command_line
from tests.e2e.conftest import WORKSPACE_TEST
from tests.e2e.flows import ACCEPT, GOAL, delegate_to_dev, deliver_ok
from tests.e2e.harness import (
    ERR_MODEL_UNAVAILABLE,
    ERR_OUTSIDE_WORKSPACE,
    REASON_BUDGET_EXHAUSTED,
    REASON_INVALID_OUTPUT,
    REASON_MODEL_UNAVAILABLE,
    expect_error,
    garbage,
    reply,
    turn,
    wait_until,
)

pytestmark = pytest.mark.mvp

DEV_MODEL = "fake-dev"


@pytest.fixture
def dev_on_llm(spec):
    """把 dev 换成使用替身大模型。"""
    spec.roles["dev"]["model"] = DEV_MODEL
    return spec


def _wait_requests(llm, n):
    return wait_until(
        lambda: llm.requests_for(DEV_MODEL), lambda r: len(r) >= n, what=f"{DEV_MODEL} 收到 {n} 次请求"
    )


def tool(name, **args):
    return turn("call_tool", tool=name, args=args)


# ---------------------------------------------------------- AGENT-001 ----
@pytest.mark.feature("F-AGENT-001")
def test_F_AGENT_001_a_role_decisions_come_from_its_model(dev_on_llm, launch, model, llm):
    llm.answer(DEV_MODEL, reply("deliver", status="success", artifact="login.py"))
    org = launch()
    _, child = delegate_to_dev(org, model, pm_after=[turn("accept")])
    t = org.wait_task(child["id"], "succeeded")
    assert t["result"]["artifact"] == "login.py"
    assert llm.requests_for(DEV_MODEL)


@pytest.mark.feature("F-AGENT-001")
def test_F_AGENT_001_b_unavailable_model_fails_launch(dev_on_llm, api, model, llm, record_dir, tmp_path):
    llm.unavailable(DEV_MODEL)
    path = dev_on_llm.write(tmp_path / "org.yaml")
    err = expect_error(
        lambda: api.launch(path, model=model, llm=llm, record_dir=record_dir), ERR_MODEL_UNAVAILABLE
    )
    assert DEV_MODEL in str(err.reason)
    assert model.calls == []
    assert llm.requests == []  # 没有换用其他模型去调用


@pytest.mark.feature("F-AGENT-001")
def test_F_AGENT_001_c_runtime_model_failure_fails_the_task_and_keeps_the_org_alive(
    dev_on_llm, api, launch, model, llm, tmp_path
):
    """启动检查通过后模型才不可用：当前任务失败并通知发起方，组织仍可继续接受任务。"""
    org = launch()
    llm.unavailable(DEV_MODEL)  # 启动检查已经通过，模拟运行期服务中断

    _, child = delegate_to_dev(org, model)
    failed = org.wait_task(child["id"], "failed")
    assert failed["failure_reason"] == REASON_MODEL_UNAVAILABLE
    wait_until(
        lambda: [
            o
            for o in model.observations("pm", "task_failed")
            if o["task"]["failure_reason"] == REASON_MODEL_UNAVAILABLE
        ],
        lambda o: len(o) == 1,
        what="pm 收到运行期模型故障通知",
    )

    # 故障也要进入录制，便于事后审计与回放定位。
    path = org.export_recording(tmp_path / "model-failure.rec")
    calls = api.load_recording(path)["model_calls"]
    assert any(
        call["role"] == "dev" and call["turn"] is None and "model_unavailable" in str(call.get("text"))
        for call in calls
    )

    # 调度线程没有被故障带走：组织仍能接受并查询新任务。
    second = org.submit("第二个目标", "-", to="pm")
    assert org.task(second)["state"] in {"accepted", "running"}


# ---------------------------------------------------------- AGENT-003 ----
DUTY = "只修改 Dart 代码，不碰构建脚本"


@pytest.mark.feature("F-AGENT-003")
def test_F_AGENT_003_a_duty_is_queryable_and_part_of_every_decision(dev_on_llm, launch, model, llm):
    dev_on_llm.roles["dev"]["duty"] = DUTY
    llm.answer(DEV_MODEL, reply("report", progress="开始"))
    org = launch()
    assert org.agents()["dev"]["duty"] == DUTY
    delegate_to_dev(org, model)
    for request in _wait_requests(llm, 1):
        assert DUTY in llm.prompt_text(request)


@pytest.mark.feature("F-AGENT-003")
def test_F_AGENT_003_b_role_without_duty_still_launches(launch):
    org = launch()
    assert org.agents()["qa"]["duty"] is None


# ---------------------------------------------------------- AGENT-004 ----
@pytest.mark.feature("F-AGENT-004")
def test_F_AGENT_004_a_agent_reads_and_writes_inside_the_workspace(spec, workspace, launch, model):
    spec.with_workspace(str(workspace), WORKSPACE_TEST)
    org = launch()
    delegate_to_dev(
        org, model, dev=[tool("write_file", path="ok.txt", content="yes"), tool("read_file", path="ok.txt")]
    )
    w, r = wait_until(
        lambda: model.action_results("dev", "call_tool"), lambda r: len(r) == 2, what="两次工具调用"
    )
    assert w["ok"] is True
    assert r["ok"] is True
    assert r["result"]["content"].strip() == "yes"


@pytest.mark.feature("F-AGENT-004")
def test_F_AGENT_004_b_escaping_the_workspace_is_blocked(spec, workspace, launch, model):
    spec.with_workspace(str(workspace), WORKSPACE_TEST)
    org = launch()
    delegate_to_dev(org, model, dev=[tool("write_file", path="../escape.txt", content="x")])
    [r] = wait_until(
        lambda: model.action_results("dev", "call_tool"), lambda r: len(r) == 1, what="工具调用结果"
    )
    assert r["ok"] is False
    assert r["error"] == ERR_OUTSIDE_WORKSPACE
    assert org.violations("dev") == 1
    assert not (workspace.parent / "escape.txt").exists()


# ---------------------------------------------------------- AGENT-005 ----
@pytest.mark.feature("F-AGENT-005")
def test_F_AGENT_005_a_working_copies_do_not_overwrite_each_other(spec, workspace, launch, model):
    spec.with_workspace(str(workspace), WORKSPACE_TEST)
    spec.role("dev2", reports_to="pm", tools=["read_file", "write_file"])
    model.script(
        "pm",
        turn("delegate", to="dev", goal="改 ok.txt", acceptance="-"),
        turn("delegate", to="dev2", goal="改 ok.txt", acceptance="-"),
    )
    for name in ("dev", "dev2"):
        model.script(name, tool("write_file", path="ok.txt", content=name), tool("read_file", path="ok.txt"))
    org = launch()
    org.submit("并行修改", "-", to="pm")

    for name in ("dev", "dev2"):
        results = wait_until(
            lambda n=name: model.action_results(n, "call_tool"),
            lambda r: len(r) == 2,
            what=f"{name} 读写完成",
        )
        assert results[1]["result"]["content"].strip() == name
    assert (workspace / "ok.txt").read_text().strip() == "no"


@pytest.mark.feature("F-AGENT-005")
def test_F_AGENT_005_b_delivered_change_merges_back_into_the_workspace(spec, workspace, launch, model):
    spec.with_workspace(str(workspace), WORKSPACE_TEST)
    org = launch()
    _, child = delegate_to_dev(
        org,
        model,
        dev=[tool("write_file", path="ok.txt", content="yes\n"), deliver_ok()],
        pm_after=[turn("accept")],
    )
    t = org.wait_task(child["id"], "succeeded")
    change = t["result"]["change"]

    subprocess.run(["git", "apply", "-"], input=change, text=True, cwd=workspace, check=True)
    assert subprocess.run(split_command_line(WORKSPACE_TEST), cwd=workspace).returncode == 0


# ---------------------------------------------------------- AGENT-006 ----
@pytest.mark.feature("F-AGENT-006")
def test_F_AGENT_006_a_running_tests_reports_the_outcome(spec, workspace, launch, model):
    spec.with_workspace(str(workspace), WORKSPACE_TEST)
    model.script("pm", turn("delegate", to="qa", goal="跑一遍测试", acceptance="-"))
    model.script("qa", tool("run_tests"))
    org = launch()
    org.submit("验证", "-", to="pm")
    [r] = wait_until(
        lambda: model.action_results("qa", "call_tool"), lambda r: len(r) == 1, what="qa 跑完测试"
    )
    assert r["ok"] is True
    assert r["result"]["passed"] is False
    assert isinstance(r["result"]["output"], str)


# ---------------------------------------------------------- AGENT-007 ----
@pytest.mark.feature("F-AGENT-007")
def test_F_AGENT_007_a_context_has_goal_and_acceptance(dev_on_llm, launch, model, llm):
    llm.answer(DEV_MODEL, reply("report", progress="开始"))
    org = launch()
    delegate_to_dev(org, model)
    [first, *_] = _wait_requests(llm, 1)
    text = llm.prompt_text(first)
    assert GOAL in text
    assert ACCEPT in text


@pytest.mark.feature("F-AGENT-007")
def test_F_AGENT_007_b_redo_context_has_progress_and_rejection_reason(dev_on_llm, launch, model, llm):
    llm.answer(
        DEV_MODEL,
        reply("report", progress="完成 80%"),
        reply("deliver", status="success", artifact="v1"),
        reply("deliver", status="success", artifact="v2"),
    )
    org = launch()
    _, child = delegate_to_dev(org, model, pm_after=[turn("reject", reason="缺少错误处理")])
    org.wait_task(child["id"], "delivered")
    wait_until(lambda: org.task(child["id"]), lambda t: t["rejections"] == 1, what="被打回一次")
    last = _wait_requests(llm, 3)[-1]
    text = llm.prompt_text(last)
    assert "完成 80%" in text
    assert "缺少错误处理" in text


@pytest.mark.feature("F-AGENT-007")
def test_F_AGENT_007_c_context_has_knowledge_read_earlier(dev_on_llm, launch, model, llm):
    llm.answer(DEV_MODEL, reply("read_kb", key="policy/code-style"), reply("report", progress="按规范写"))
    org = launch()
    delegate_to_dev(org, model)
    second = _wait_requests(llm, 2)[1]
    assert "PEP 8" in llm.prompt_text(second)


# ---------------------------------------------------------- AGENT-008 ----
@pytest.mark.feature("F-AGENT-008")
def test_F_AGENT_008_a_one_invalid_output_is_retried(dev_on_llm, launch, model, llm):
    llm.answer(DEV_MODEL, garbage(), reply("deliver", status="success", artifact="login.py"))
    org = launch()
    _, child = delegate_to_dev(org, model)
    t = org.wait_task(child["id"], "delivered")
    assert t["result"]["artifact"] == "login.py"
    assert t["progress"] == []  # 无效的那次没有产生任何动作
    assert len(llm.requests_for(DEV_MODEL)) == 2


@pytest.mark.feature("F-AGENT-008")
def test_F_AGENT_008_b_too_many_invalid_outputs_fail_the_task(dev_on_llm, launch, model, llm):
    llm.answer(DEV_MODEL, garbage(), garbage(), garbage(), reply("deliver", status="success", artifact="x"))
    org = launch()
    _, child = delegate_to_dev(org, model)
    t = org.wait_task(child["id"], "failed")
    assert t["failure_reason"] == REASON_INVALID_OUTPUT
    wait_until(
        lambda: [
            o
            for o in model.observations("pm", "task_failed")
            if o["task"]["failure_reason"] == REASON_INVALID_OUTPUT
        ],
        lambda o: len(o) == 1,
        what="pm 收到无效输出通知",
    )


# ---------------------------------------------------------- AGENT-009 ----
@pytest.mark.feature("F-AGENT-009")
def test_F_AGENT_009_a_model_usage_is_charged_to_the_budget(dev_on_llm, launch, model, llm):
    llm.answer(
        DEV_MODEL,
        reply("report", progress="开始", cost=3),
        reply("deliver", status="success", artifact="login.py", cost=4),
    )
    org = launch()
    _, child = delegate_to_dev(org, model, pm_after=[turn("accept")])
    org.wait_task(child["id"], "succeeded")
    assert org.budget("dev")["used"] == 7


@pytest.mark.feature("F-AGENT-009")
def test_F_AGENT_009_b_model_usage_can_exhaust_the_budget(dev_on_llm, launch, model, llm):
    dev_on_llm.roles["dev"]["budget"] = 5
    llm.answer(
        DEV_MODEL,
        reply("report", progress="开始", cost=3),
        reply("deliver", status="success", artifact="login.py", cost=4),
    )
    org = launch()
    _, child = delegate_to_dev(org, model)
    t = org.wait_task(child["id"], "failed")
    assert t["failure_reason"] == REASON_BUDGET_EXHAUSTED
