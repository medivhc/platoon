"""测试基础设施自身的检查（不涉及 Platoon 的功能行为）。"""

from __future__ import annotations

import pytest
import yaml

from tests.e2e.harness import (
    OrgHarness,
    PlatoonNotImplemented,
    ScriptedModel,
    load_api,
    mvp_org,
    turn,
    wait_until,
)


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


def test_missing_implementation_is_reported_as_not_implemented():
    try:
        load_api()
    except PlatoonNotImplemented:
        pass  # 尚未实现时的预期结果
    else:
        pytest.skip("platoon.api 已存在")
