"""F-LIFE-002 按需激活与休眠。

默认 `lifecycle.idle_timeout_s = 0` 保持旧行为：任务一结束立即回到待命。
正数阈值让刚完成任务的 agent 保持 ``active`` 至多该秒数，到期后转 ``standby``
并在监督事件里记录一条 ``agent_slept``；休眠期间不产生回合/模型调用/预算消耗，
新任务可再次唤醒，``suspended`` / ``exited`` 不会被改写。
"""

from __future__ import annotations

import json

import pytest
import yaml

from tests.e2e.harness import (
    ERR_INVALID_ORG_SPEC,
    WAIT,
    ScriptedModel,
    expect_error,
    stays,
    stop_org,
    turn,
    wait_until,
)
from tests.e2e.harness.timing import scaled
from tests.support import dump_json, load_json, run_cli

pytestmark = [pytest.mark.feature("F-LIFE-002"), pytest.mark.later]

IDLE = scaled(0.2)


def _sleep_events(org, agent: str | None = None) -> list[dict]:
    events = [e for e in org.supervisor()["events"] if e.get("kind") == "agent_slept"]
    if agent is not None:
        events = [e for e in events if e.get("agent") == agent]
    return events


def _deliver_once(org, role: str = "dev", goal: str = "完成一个小目标") -> str:
    task = org.submit(goal, "可以交付", to=role)
    org.wait_task(task, "succeeded")
    return task


@pytest.mark.parametrize("value", [-1, True, "1", float("nan"), float("inf")])
def test_F_LIFE_002_f_invalid_lifecycle_idle_timeout_is_rejected(spec, launch, value):
    spec.with_lifecycle(idle_timeout_s=value)
    error = expect_error(lambda: launch(spec), ERR_INVALID_ORG_SPEC)
    assert error.location == "lifecycle.idle_timeout_s"


@pytest.mark.parametrize("value", [-0.5, False, "fast", float("nan"), float("-inf")])
def test_F_LIFE_002_f_invalid_role_idle_timeout_is_rejected(spec, launch, value):
    spec.roles["dev"]["idle_timeout_s"] = value
    error = expect_error(lambda: launch(spec), ERR_INVALID_ORG_SPEC)
    assert error.location == "roles.dev.idle_timeout_s"


def test_F_LIFE_002_f_non_mapping_lifecycle_is_rejected(spec, launch):
    spec.lifecycle = "always"  # type: ignore[assignment]
    error = expect_error(lambda: launch(spec), ERR_INVALID_ORG_SPEC)
    assert error.location == "lifecycle"


def test_F_LIFE_002_f_cli_validate_rejects_bad_lifecycle_without_traceback(tmp_path):
    path = tmp_path / "bad-lifecycle.yaml"
    path.write_text(
        """\
org: bad-lifecycle
lifecycle:
  idle_timeout_s: -1
roles:
  dev:
    reports_to: null
    budget: 10
    model: scripted
""",
        encoding="utf-8",
    )

    result = run_cli(["validate", str(path), "--json"], cwd=tmp_path)

    assert result.returncode != 0
    assert "invalid_org_spec" in result.stderr
    assert "Traceback" not in result.stderr


def test_F_LIFE_002_a_default_zero_returns_to_standby_immediately(launch, model):
    model.script("dev", turn("report", progress="开始"), WAIT)
    org = launch()
    task = org.submit("立即待命", "可取消", to="dev")
    org.wait_task(task, "running")
    org.wait_agent("dev", "active")

    org.cancel(task)
    org.wait_task(task, "cancelled")
    org.wait_agent("dev", "standby")
    assert _sleep_events(org) == []


def test_F_LIFE_002_b_idle_timeout_keeps_active_then_sleeps_once(spec, launch, model):
    model.script("dev", turn("deliver", status="success", artifact="one.txt"))
    org = launch(spec.with_lifecycle(idle_timeout_s=IDLE))
    task = _deliver_once(org)

    # 刚完成任务时仍保持 active，不会在阈值前提前休眠。
    assert org.task(task)["state"] == "succeeded"
    stays(lambda: org.agents()["dev"]["state"], lambda state: state == "active", duration=0.05)
    wait_until(
        lambda: org.agents()["dev"]["state"],
        lambda state: state == "standby",
        what="dev 空闲超时后回到待命",
    )
    [event] = _sleep_events(org, "dev")
    assert event["task"] is None

    # 同一段空闲不重复记录：等待超过一个阈值后仍只有一条。
    stays(lambda: len(_sleep_events(org, "dev")), lambda count: count == 1, duration=0.15)
    assert org.supervisor()["events"].count(event) == 1


def test_F_LIFE_002_c_sleeping_consumes_no_calls_and_new_task_wakes(spec, launch, model):
    model.script(
        "dev",
        turn("deliver", status="success", artifact="one.txt"),
        turn("deliver", status="success", artifact="two.txt"),
    )
    org = launch(spec.with_lifecycle(idle_timeout_s=IDLE))
    _deliver_once(org, goal="第一份")
    wait_until(
        lambda: org.agents()["dev"]["state"],
        lambda state: state == "standby",
        what="dev 进入休眠",
    )

    calls_before = len(model.calls_for("dev"))
    budget_before = org.budget("dev")
    usage_before = org.usage("dev")
    sleeps_before = len(_sleep_events(org, "dev"))
    stays(
        lambda: (
            org.agents()["dev"]["state"],
            len(model.calls_for("dev")),
            org.budget("dev"),
            org.usage("dev"),
            len(_sleep_events(org, "dev")),
        ),
        lambda seen: seen
        == (
            "standby",
            calls_before,
            budget_before,
            usage_before,
            sleeps_before,
        ),
        duration=0.15,
    )

    _deliver_once(org, goal="第二份")
    assert len(model.calls_for("dev")) == calls_before + 1
    wait_until(
        lambda: org.agents()["dev"]["state"],
        lambda state: state == "standby",
        what="dev 完成新任务后再次休眠",
    )
    wait_until(
        lambda: len(_sleep_events(org, "dev")),
        lambda count: count == sleeps_before + 1,
        what="新空闲段记录第二条 agent_slept",
    )


def test_F_LIFE_002_d_role_override_beats_global_and_validate_reports_it(
    spec, launch, model, tmp_path
):
    long_idle = scaled(0.6)
    short_idle = scaled(0.15)
    spec.with_lifecycle(idle_timeout_s=long_idle)
    spec.roles["dev"]["idle_timeout_s"] = short_idle
    model.script("dev", turn("deliver", status="success", artifact="dev.txt"))
    model.script("qa", turn("deliver", status="success", artifact="qa.txt"))
    org = launch(spec)
    org.submit("dev 任务", "完成", to="dev")
    org.wait_task("t1", "succeeded")
    org.submit("qa 任务", "完成", to="qa")
    org.wait_task("t2", "succeeded")

    wait_until(
        lambda: org.agents()["dev"]["state"],
        lambda state: state == "standby",
        what="dev 按更短的角色级阈值先休眠",
    )
    assert org.agents()["qa"]["state"] == "active"
    assert _sleep_events(org, "dev")
    assert not _sleep_events(org, "qa")

    wait_until(
        lambda: org.agents()["qa"]["state"],
        lambda state: state == "standby",
        what="qa 按全局阈值最终休眠",
    )
    assert _sleep_events(org, "qa")

    spec_path = spec.write(tmp_path / "lifecycle.yaml")
    validated = run_cli(["validate", str(spec_path), "--json"], cwd=tmp_path)
    assert validated.returncode == 0, validated.stderr
    summary = json.loads(validated.stdout)
    assert summary["lifecycle"]["idle_timeout_s"] == pytest.approx(long_idle)
    effective = summary["lifecycle"]["effective_idle_timeout_s"]
    assert effective["dev"] == pytest.approx(short_idle)
    assert effective["pm"] == pytest.approx(long_idle)
    assert effective["qa"] == pytest.approx(long_idle)


def test_F_LIFE_002_e_suspended_and_exited_are_not_rewritten_by_idle_timeout(spec, launch, model):
    short_idle = scaled(0.04)
    bad = turn("call_tool", tool="run_tests")
    model.script("dev", bad, bad, bad)
    org = launch(spec.with_lifecycle(idle_timeout_s=short_idle))
    # pm 把任务委派给 dev，dev 连续三次越权工具调用后被暂停。
    model.script("pm", turn("delegate", to="dev", goal="写代码", acceptance="能跑"), WAIT)
    root = org.submit("交付登录功能", "可以登录", to="pm")
    child = org.wait_child(root, "dev")
    org.wait_agent("dev", "suspended")
    org.wait_task(child["id"], "failed")
    stays(
        lambda: org.agents()["dev"]["state"],
        lambda state: state == "suspended",
        duration=0.2,
    )
    assert not _sleep_events(org, "dev")

    org.stop()
    assert {agent["state"] for agent in org.agents().values()} == {"exited"}
    stays(
        lambda: {agent["state"] for agent in org.agents().values()},
        lambda states: states == {"exited"},
        duration=0.15,
    )
    assert not [e for e in _sleep_events(org) if e.get("agent") in {"dev", "pm", "qa"}]


def test_F_LIFE_002_g_recording_keeps_lifecycle_and_old_recordings_replay(
    api, spec, launch, model, tmp_path
):
    spec.with_lifecycle(idle_timeout_s=0.5).role("dev", reports_to="pm", idle_timeout_s=0.25)
    model.script("dev", turn("deliver", status="success", artifact="one.txt"))
    org = launch(spec)
    task = _deliver_once(org)
    path = org.export_recording(tmp_path / "lifecycle.rec")

    recorded = load_json(path)
    assert recorded["org"]["lifecycle"]["idle_timeout_s"] == 0.5
    assert recorded["org"]["roles"]["dev"]["idle_timeout_s"] == 0.25

    replayed = api.replay(path, model=ScriptedModel())
    try:
        assert replayed.task(task)["state"] == "succeeded"
    finally:
        stop_org(replayed)
    assert api.compare(path)["changed"] is False

    old = load_json(path)
    old["org"].pop("lifecycle", None)
    for role in old["org"]["roles"].values():
        role.pop("idle_timeout_s", None)
    old_path = tmp_path / "old-lifecycle.rec"
    dump_json(old_path, old)
    assert "lifecycle" not in api.load_recording(old_path)["org"]

    old_replayed = api.replay(old_path, model=ScriptedModel())
    try:
        assert old_replayed.task(task)["state"] == "succeeded"
    finally:
        stop_org(old_replayed)
    assert api.compare(old_path)["changed"] is False
