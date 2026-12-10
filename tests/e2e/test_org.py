"""第 1 节 组织定义与启动（ORG）"""

from __future__ import annotations

import pytest

from tests.e2e.harness import ERR_INVALID_ORG_SPEC, mvp_org

pytestmark = pytest.mark.mvp


@pytest.mark.feature("F-ORG-001")
def test_F_ORG_001_a_launch_starts_every_declared_agent_in_standby(launch):
    org = launch()
    agents = org.agents()
    assert set(agents) == {"pm", "dev", "qa"}
    for name in ("pm", "dev", "qa"):
        assert agents[name]["state"] == "standby"


@pytest.mark.feature("F-ORG-001")
def test_F_ORG_001_b_launched_org_accepts_a_goal_immediately(launch, model):
    org = launch()
    tid = org.submit("交付登录功能", "可以登录", to="pm")
    org.wait_task(tid, "accepted", "running")


def _launch_expecting_rejection(api, spec, model, record_dir, tmp_path):
    path = spec.write(tmp_path / "org.yaml")
    with pytest.raises(Exception) as info:
        api.launch(path, model=model, record_dir=record_dir)
    err = info.value
    assert getattr(err, "code", None) == ERR_INVALID_ORG_SPEC, f"异常缺少 invalid_org_spec 代码：{err!r}"
    return err


@pytest.mark.feature("F-ORG-002")
def test_F_ORG_002_a_reporting_cycle_is_rejected_and_nothing_starts(api, model, record_dir, tmp_path):
    spec = mvp_org()
    spec.roles["dev"]["reports_to"] = "qa"
    spec.roles["qa"]["reports_to"] = "dev"
    err = _launch_expecting_rejection(api, spec, model, record_dir, tmp_path)
    where = f"{err.location} {err.reason}"
    assert "dev" in where, f"错误没有指出成环的角色：{where}"
    assert "qa" in where, f"错误没有指出成环的角色：{where}"
    assert model.calls == []  # 没有任何 agent 被启动


@pytest.mark.feature("F-ORG-002")
def test_F_ORG_002_b_unknown_role_reference_is_rejected(api, model, record_dir, tmp_path):
    spec = mvp_org()
    spec.roles["dev"]["reports_to"] = "cto"
    err = _launch_expecting_rejection(api, spec, model, record_dir, tmp_path)
    assert err.location == "roles.dev.reports_to"
    assert "cto" in err.reason


@pytest.mark.feature("F-ORG-002")
def test_F_ORG_002_c_missing_required_field_is_rejected(api, model, record_dir, tmp_path):
    spec = mvp_org()
    del spec.roles["qa"]["budget"]
    err = _launch_expecting_rejection(api, spec, model, record_dir, tmp_path)
    assert err.location == "roles.qa.budget"


@pytest.mark.feature("F-ORG-003")
def test_F_ORG_003_a_org_tree_shows_reporting_lines_and_states(launch):
    org = launch()
    tree = org.tree()
    assert tree["name"] == "human"
    [pm] = tree["children"]
    assert pm["name"] == "pm"
    assert pm["state"] == "standby"
    assert {c["name"] for c in pm["children"]} == {"dev", "qa"}
    for c in pm["children"]:
        assert c["children"] == []
        assert c["state"] == "standby"
