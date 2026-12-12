"""测试基础设施自身的检查（不涉及 Platoon 的功能行为）。"""

from __future__ import annotations

import pytest
import yaml

from tests.e2e.harness import (
    OrgHarness,
    PlatoonNotImplemented,
    ScriptedModel,
    expect_error,
    load_api,
    mvp_org,
    stop_org,
    turn,
    wait_until,
)
from tests.e2e.harness.harness import POLL_INTERVAL_MAX, next_poll_interval


def test_mvp_org_spec_round_trips_through_yaml(tmp_path):
    path = mvp_org().write(tmp_path / "org.yaml")
    data = yaml.safe_load(path.read_text())
    assert set(data["roles"]) == {"pm", "dev", "qa"}
    assert data["roles"]["dev"]["reports_to"] == "pm"


def test_scripted_model_serves_turns_in_order_and_records_calls():
    m = ScriptedModel().script("qa", turn("reject", reason="缺测试"), turn("accept"))
    assert m.next_turn("qa", "obs1")["action"] == "reject"
    assert m.next_turn("qa", "obs2")["action"] == "accept"
    assert m.next_turn("qa", "obs3") is None
    assert len(m.calls_for("qa")) == 3


def test_unknown_action_is_rejected_when_writing_a_script():
    with pytest.raises(ValueError):
        turn("fly")


def test_wait_until_reports_last_observation_on_timeout():
    with pytest.raises(AssertionError, match="最后观察到：3"):
        wait_until(lambda: 3, lambda v: v == 4, timeout=0.05)


def test_harness_rejects_undefined_states():
    class Dummy:
        def task(self, _):
            return {"state": "running"}

    with pytest.raises(AssertionError, match="未定义的任务状态"):
        OrgHarness(Dummy()).wait_task("t1", "done")


def test_wait_agent_tolerates_an_agent_that_is_not_registered_yet():
    class Dummy:
        def __init__(self):
            self.probes = 0

        def agents(self):
            self.probes += 1
            return {} if self.probes == 1 else {"dev": {"state": "active"}}

    assert OrgHarness(Dummy()).wait_agent("dev", "active", timeout=1.0)["state"] == "active"


def test_wait_task_tolerates_a_task_that_is_not_visible_yet():
    class Dummy:
        def __init__(self):
            self.probes = 0

        def task(self, _):
            self.probes += 1
            if self.probes == 1:
                raise KeyError("task")
            return {"state": "running"}

    assert OrgHarness(Dummy()).wait_task("t1", "running", timeout=1.0)["state"] == "running"


def test_missing_implementation_is_reported_as_not_implemented():
    try:
        load_api()
    except PlatoonNotImplemented:
        pass  # 尚未实现时的预期结果
    else:
        pytest.skip("platoon.api 已存在")


class _Coded(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _raise(exc):
    def fn():
        raise exc

    return fn


def test_expect_error_returns_the_matching_error():
    err = expect_error(_raise(_Coded("kb_not_found")), "kb_not_found")
    assert err.code == "kb_not_found"


def test_expect_error_lets_not_implemented_through():
    with pytest.raises(NotImplementedError):
        expect_error(_raise(NotImplementedError("骨架")), "kb_not_found")


def test_expect_error_fails_on_wrong_code_or_no_error():
    with pytest.raises(AssertionError, match="期望错误代码"):
        expect_error(_raise(_Coded("other")), "kb_not_found")
    with pytest.raises(AssertionError, match="没有抛出"):
        expect_error(lambda: None, "kb_not_found")


def test_poll_interval_backs_off_to_the_cap():
    assert next_poll_interval(0.001) == 0.002
    assert next_poll_interval(0.01) == 0.02
    assert next_poll_interval(0.02) == POLL_INTERVAL_MAX


def test_poll_interval_rejects_non_positive_values():
    with pytest.raises(ValueError, match="轮询间隔"):
        next_poll_interval(0)


def test_stop_org_closes_a_scheduler_left_running_by_a_replayed_stop():
    calls: list[str] = []

    class Scheduler:
        def is_running(self):
            return True

        def stop(self):
            calls.append("scheduler.stop")

    class Org:
        scheduler = Scheduler()

        def stop(self):
            calls.append("org.stop")

    stop_org(Org())
    assert calls == ["org.stop", "scheduler.stop"]


def test_stop_org_leaves_an_already_stopped_scheduler_alone():
    calls: list[str] = []

    class Scheduler:
        def is_running(self):
            return False

        def stop(self):
            calls.append("scheduler.stop")

    class Org:
        scheduler = Scheduler()

        def stop(self):
            calls.append("org.stop")

    stop_org(Org())
    assert calls == ["org.stop"]
