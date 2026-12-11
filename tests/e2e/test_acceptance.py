"""产品视角验收测试：把 FEATURES.md 附录的 MVP 验收场景拆成用户旅程。

与按功能点编号组织的 ``test_<模块>.py`` 不同，本文件只站在这几类用户的角度：

- 人类负责人：下发目标、验收结果、取消/停止组织；
- 上级 agent：拆解目标、验收下级交付、处理失败；
- 下级 agent：汇报进度、交付、被拒后重做；
- 组织治理者：频道订阅边界、共享知识的单一写入者。

因此每个用例都覆盖多个功能点，并优先断言"用户能看到什么"，而不是内部模块行为。
受当前实现阶段限制、暂时无法端到端验收的旅程不写进这里，而是记录在 P-P1 的验收缺口
清单里，避免把尚未实现的路径伪装成"已通过"。
"""

from __future__ import annotations

import pytest

from tests.e2e.flows import delegate_to_dev, deliver_ok
from tests.e2e.harness import (
    ERR_KB_NOT_OWNER,
    WAIT,
    stays,
    turn,
    wait_until,
)

pytestmark = pytest.mark.mvp


# --------------------------------------------------------------- 交付闭环 ----
@pytest.mark.feature("F-TASK-001")
@pytest.mark.feature("F-TASK-004")
@pytest.mark.feature("F-TASK-007")
def test_acceptance_pm_coordinates_dev_and_qa_workstreams(launch, model):
    """人类把目标交给 PM，PM 拆成开发与测试两条工作流并逐条验收。"""
    org = launch()
    model.script(
        "pm",
        turn("delegate", to="dev", goal="实现登录接口", acceptance="单测全部通过"),
        turn("delegate", to="qa", goal="补齐登录接口测试", acceptance="覆盖成功与失败路径"),
        WAIT,
        turn("accept"),
        WAIT,
        turn("accept"),
    )
    model.script("dev", turn("report", progress="接口实现完成"), deliver_ok("login.py"))
    model.script("qa", turn("report", progress="测试用例完成"), deliver_ok("test_login.py"))

    root = org.submit("交付登录功能", "用户可以登录", to="pm")
    dev_task = org.wait_child(root, "dev", "succeeded")
    qa_task = org.wait_child(root, "qa", "succeeded")

    assert dev_task["result"] == {"artifact": "login.py"}
    assert qa_task["result"] == {"artifact": "test_login.py"}
    assert dev_task["progress"] == ["接口实现完成"]
    assert qa_task["progress"] == ["测试用例完成"]

    goal = org.task(root)
    assert (goal["issuer"], goal["assignee"]) == ("human", "pm")
    assert [org.task(cid)["assignee"] for cid in goal["children"]] == ["dev", "qa"]
    assert {org.task(cid)["state"] for cid in goal["children"]} == {"succeeded"}


@pytest.mark.feature("F-TASK-005")
def test_acceptance_rework_round_trip_ends_with_acceptance(launch, model):
    """PM 打回一次，Dev 带着原因重做，第二次交付被验收通过。"""
    org = launch()
    model.script(
        "pm",
        turn("delegate", to="dev", goal="实现登录接口", acceptance="单测全部通过"),
        WAIT,
        turn("reject", reason="缺少错误处理"),
        WAIT,
        turn("accept"),
    )
    model.script(
        "dev",
        turn("report", progress="完成 80%"),
        deliver_ok("login_v1.py"),
        turn("report", progress="补上错误处理"),
        deliver_ok("login_v2.py"),
    )

    root = org.submit("交付登录功能", "用户可以登录", to="pm")
    child = org.wait_child(root, "dev", "succeeded")

    assert child["rejections"] == 1
    assert child["result"] == {"artifact": "login_v2.py"}
    assert child["progress"] == ["完成 80%", "补上错误处理"]

    [rejected] = wait_until(
        lambda: model.observations("dev", "task_rejected"),
        lambda items: len(items) == 1,
        what="dev 收到一次打回",
    )
    assert rejected["reason"] == "缺少错误处理"


@pytest.mark.feature("F-TASK-004")
def test_acceptance_human_issued_task_succeeds_without_review(launch, model):
    """人类直接下发给执行方的任务，交付成功即完成，不经过额外验收。"""
    org = launch()
    model.script("dev", turn("report", progress="完成 100%"), deliver_ok("login.py"))

    task_id = org.submit("实现登录接口", "单测全部通过", to="dev")
    done = org.wait_task(task_id, "succeeded")

    assert done["state"] == "succeeded"
    assert done["result"] == {"artifact": "login.py"}
    assert done["progress"] == ["完成 100%"]
    org.wait_agent("dev", "standby")


@pytest.mark.feature("F-TASK-004")
def test_acceptance_failure_reaches_the_person_who_delegated(launch, model):
    """执行方交付失败时，委派方能看到失败原因，而不是任务悄悄消失。"""
    org = launch()
    model.script("pm", turn("delegate", to="dev", goal="实现登录接口", acceptance="单测全部通过"), WAIT)
    model.script("dev", turn("deliver", status="failure", reason="依赖的库无法安装"))

    root = org.submit("交付登录功能", "用户可以登录", to="pm")
    child = org.wait_child(root, "dev", "failed")

    assert child["failure_reason"] == "依赖的库无法安装"
    assert child["result"] is None
    [failed] = wait_until(
        lambda: [obs for obs in model.observations("pm", "task_failed") if obs["task"]["id"] == child["id"]],
        lambda items: len(items) == 1,
        what="pm 收到失败通知",
    )
    assert failed["task"]["failure_reason"] == "依赖的库无法安装"


# ------------------------------------------------------------- 取消与停止 ----
@pytest.mark.feature("F-TASK-006")
def test_acceptance_human_cancels_a_goal_and_all_workstreams_stop(launch, model):
    """人类取消最初的目标时，它派生出的开发和测试任务一起停止。"""
    org = launch()
    model.script(
        "pm",
        turn("delegate", to="dev", goal="写代码", acceptance="能跑"),
        turn("delegate", to="qa", goal="写测试", acceptance="能跑"),
    )
    model.script("dev", turn("report", progress="写代码中"))
    model.script("qa", turn("report", progress="写测试中"))

    root = org.submit("交付登录功能", "用户可以登录", to="pm")
    dev_task = org.wait_child(root, "dev", "running")
    qa_task = org.wait_child(root, "qa", "running")

    org.cancel(root)

    for task_id in (root, dev_task["id"], qa_task["id"]):
        org.wait_task(task_id, "cancelled")
    for agent in ("dev", "qa"):
        wait_until(
            lambda name=agent: model.observations(name, "task_cancelled"),
            lambda items: len(items) == 1,
            what=f"{agent} 收到取消通知",
        )


@pytest.mark.feature("F-TASK-006")
def test_acceptance_human_can_cancel_after_delivery_but_before_acceptance(launch, model):
    """下级已交付、上级尚未验收时，人类仍可取消整个目标。"""
    org = launch()
    model.script("pm", turn("delegate", to="dev", goal="实现登录接口", acceptance="单测全部通过"), WAIT)
    model.script("dev", deliver_ok("login.py"))

    root = org.submit("交付登录功能", "用户可以登录", to="pm")
    child = org.wait_child(root, "dev", "delivered")

    org.cancel(root)

    org.wait_task(root, "cancelled")
    org.wait_task(child["id"], "cancelled")


@pytest.mark.feature("F-LIFE-003")
def test_acceptance_stopping_the_org_leaves_no_orphan_tasks_and_history_remains(launch, model):
    """停止组织：进行中任务以已取消收尾，所有 agent 退出，历史仍可查询，重复停止安全。"""
    org = launch()
    _, child = delegate_to_dev(org, model, dev=[turn("report", progress="进行中")], wait_states=("running",))

    org.stop()

    stopped = org.task(child["id"])
    assert stopped["state"] == "cancelled"
    assert stopped["failure_reason"] == "org_stopped"
    assert {agent["state"] for agent in org.agents().values()} == {"exited"}
    assert org.tree()["children"][0]["state"] == "exited"
    assert org.task(child["id"]) == stopped  # stop 之后查询不受影响

    org.stop()  # 幂等
    assert org.task(child["id"])["state"] == "cancelled"


# ------------------------------------------------------------- 组织治理 ----
@pytest.mark.feature("F-COMM-001")
def test_acceptance_channel_messages_only_reach_subscribers_and_never_wake_agents(launch, model):
    """人类向频道发布消息：只有订阅者收到，且不会触发任何 agent 回合。"""
    org = launch()
    calls_before = len(model.calls)

    org.publish("org/eng/dev/build", {"ok": True})
    org.publish("org/eng/qa/report", {"passed": 12})

    assert [item["channel"] for item in org.received("dev")] == ["org/eng/dev/build"]
    assert [item["channel"] for item in org.received("qa")] == ["org/eng/qa/report"]
    assert {item["channel"] for item in org.received("pm")} == {
        "org/eng/dev/build",
        "org/eng/qa/report",
    }
    stays(lambda: len(model.calls), lambda count: count == calls_before)


@pytest.mark.feature("F-COMM-001")
def test_acceptance_channel_patterns_respect_segment_boundaries(launch, spec):
    """``*`` 只匹配一段，``**`` 匹配零到多段；重复订阅只投递一次。"""
    spec.role("watcher", reports_to="pm", subscribe=["org/eng/**", "org/eng/dev/**"])
    spec.role("metrics", reports_to="pm", subscribe=["org/*/metrics"])
    org = launch()

    org.publish("org/eng", {"n": 0})
    org.publish("org/eng/metrics", {"n": 1})
    org.publish("org/eng/dev/metrics", {"n": 2})
    org.publish("org/metrics", {"n": 3})

    assert [item["channel"] for item in org.received("pm")] == [
        "org/eng",
        "org/eng/metrics",
        "org/eng/dev/metrics",
    ]
    assert [item["channel"] for item in org.received("watcher")] == [
        "org/eng",
        "org/eng/metrics",
        "org/eng/dev/metrics",
    ]
    assert [item["channel"] for item in org.received("dev")] == ["org/eng/dev/metrics"]
    assert org.received("qa") == []
    assert [item["channel"] for item in org.received("metrics")] == ["org/eng/metrics"]


@pytest.mark.feature("F-STATE-001")
@pytest.mark.feature("F-STATE-002")
def test_acceptance_knowledge_owner_updates_policy_and_everyone_reads_latest(launch, model):
    """PM 更新规范后，Dev 读到新版本；非 owner 的写入被拒绝且版本不变。"""
    org = launch()
    model.script(
        "pm",
        turn("write_kb", key="policy/code-style", value="Black"),
        WAIT,
        turn("delegate", to="dev", goal="按最新规范写代码", acceptance="符合规范"),
        WAIT,
    )
    model.script(
        "dev",
        turn("read_kb", key="policy/code-style"),
        turn("write_kb", key="policy/code-style", value="随意"),
    )

    org.submit("更新代码规范", "规范已生效", to="pm")
    wait_until(lambda: org.kb_get("policy/code-style"), lambda kb: kb["version"] == 2, what="规范被更新")

    root = org.submit("按规范写代码", "符合规范", to="pm")
    child = org.wait_child(root, "dev", "running")
    read, write = wait_until(
        lambda: [
            *model.action_results("dev", "read_kb"),
            *model.action_results("dev", "write_kb"),
        ],
        lambda items: len(items) == 2,
        what="dev 完成一次读取和一次写入",
    )

    assert read["ok"] is True
    assert read["result"] == {"value": "Black", "version": 2, "owner": "pm"}
    assert (write["ok"], write["error"]) == (False, ERR_KB_NOT_OWNER)
    assert org.kb_get("policy/code-style") == {"value": "Black", "version": 2, "owner": "pm"}
    assert child["state"] == "running"


# ------------------------------------------------------- 查询隔离与确定性 ----
@pytest.mark.feature("F-ORG-003")
def test_acceptance_query_results_are_isolated_snapshots(launch, model):
    """用户修改查询结果不会影响运行中的组织；再次查询总是最新快照。"""
    org = launch()
    model.script("dev", turn("report", progress="完成"), deliver_ok("login.py"))
    task_id = org.submit("实现登录接口", "单测全部通过", to="dev")
    org.wait_task(task_id, "succeeded")
    org.publish("org/eng/dev/build", {"ok": True})

    task = org.task(task_id)
    task["state"] = "failed"
    task["progress"].append("伪造进度")
    task["result"]["artifact"] = "tampered.py"
    assert org.task(task_id)["state"] == "succeeded"
    assert org.task(task_id)["progress"] == ["完成"]
    assert org.task(task_id)["result"] == {"artifact": "login.py"}

    agents = org.agents()
    agents["dev"]["state"] = "exited"
    assert org.agents()["dev"]["state"] == "standby"

    tree = org.tree()
    tree["children"][0]["name"] = "fake-pm"
    assert org.tree()["children"][0]["name"] == "pm"

    kb = org.kb_get("policy/code-style")
    kb["value"] = "篡改"
    assert org.kb_get("policy/code-style")["value"] == "PEP 8"

    received = org.received("dev")
    received[0]["body"]["ok"] = False
    assert org.received("dev")[0]["body"] == {"ok": True}


@pytest.mark.feature("F-REC-002")
def test_acceptance_identical_journeys_produce_identical_traces(launch, model):
    """同样输入产生同样轨迹：这是确定性回放（F-REC-002）成立的前置条件。

    这里只验证同一组织声明与同一模型输出下的两次独立运行，不涉及录制文件本身；
    回放用例仍由 ``test_rec.py`` 覆盖。
    """

    def run_once(org):
        model.script(
            "pm",
            turn("delegate", to="dev", goal="实现登录接口", acceptance="单测全部通过"),
            WAIT,
            turn("accept"),
        )
        model.script("dev", turn("report", progress="完成 50%"), deliver_ok("login.py"))
        root = org.submit("交付登录功能", "用户可以登录", to="pm")
        child = org.wait_child(root, "dev", "succeeded")
        return {"root": org.task(root), "child": org.task(child["id"])}

    first = run_once(launch())
    second = run_once(launch())

    assert first == second
