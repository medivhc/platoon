"""测试基础设施自身的检查（不涉及 Platoon 的功能行为）。"""

from __future__ import annotations

import pytest
import yaml

from tests.e2e.harness import (
    ForbiddenModel,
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


def test_wait_child_returns_the_child_task_for_the_assignee():
    class Dummy:
        def task(self, task_id):
            if task_id == "parent":
                return {"state": "running", "children": ["c1", "c2"]}
            return {
                "c1": {"assignee": "qa", "state": "running"},
                "c2": {"assignee": "dev", "state": "delivered"},
            }[task_id]

    child = OrgHarness(Dummy()).wait_child("parent", "dev", "delivered", timeout=1.0)
    assert child["assignee"] == "dev"


def test_wait_child_rejects_an_undefined_task_state():
    class Dummy:
        def task(self, _):
            return {"state": "running", "children": []}

    with pytest.raises(AssertionError, match="未定义的任务状态"):
        OrgHarness(Dummy()).wait_child("parent", "dev", "done")


def test_wait_agent_rejects_an_undefined_life_state():
    class Dummy:
        def agents(self):
            return {}

    with pytest.raises(AssertionError, match="未定义的生命周期状态"):
        OrgHarness(Dummy()).wait_agent("dev", "busy")


def test_wait_supervisor_returns_the_matching_state_and_rejects_unknown_ones():
    class Dummy:
        def supervisor(self):
            return {"state": "normal"}

    harness = OrgHarness(Dummy())
    assert harness.wait_supervisor("normal", timeout=1.0)["state"] == "normal"
    with pytest.raises(AssertionError, match="未定义的监督状态"):
        harness.wait_supervisor("bogus")


def test_forbidden_model_fails_loudly_with_the_role_name():
    with pytest.raises(AssertionError, match="回放不应调用模型：dev"):
        ForbiddenModel().next_turn("dev", {"event": "task_assigned"})


def test_harness_contract_constants_stay_in_sync_with_the_implementation():
    from platoon import errors
    from tests.e2e.harness import harness, scripted_model

    assert harness.TASK_STATES == errors.TASK_STATES
    assert harness.TERMINAL_TASK_STATES == errors.TERMINAL_TASK_STATES
    assert harness.LIFE_STATES == errors.LIFE_STATES
    assert harness.SUPERVISOR_STATES == errors.SUPERVISOR_STATES
    assert scripted_model.ACTIONS == errors.ACTION_NAMES
    assert harness.TOOLS == errors.TOOL_NAMES
    for name, value in vars(harness).items():
        if name.startswith("ERR_"):
            assert getattr(errors, name) == value, f"harness 与 errors 的错误码不一致：{name}"
        if name.startswith("REASON_"):
            assert getattr(errors, name) == value, f"harness 与 errors 的原因码不一致：{name}"


def test_free_port_is_shared_by_both_support_modules():
    from tests.support import cli, http

    assert http.free_port is cli.free_port


def test_run_cli_forwards_env_extra_and_uses_src_env(monkeypatch, tmp_path):
    import os
    import subprocess
    import sys

    from tests.support import cli

    captured: dict[str, object] = {}

    def fake_run(argv, **kwargs):
        captured["argv"] = argv
        captured.update(kwargs)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(cli.subprocess, "run", fake_run)
    cli.run_cli(["--version"], cwd=tmp_path, env_extra={"PLATOON_TEST_FLAG": "1"})

    argv = captured["argv"]
    assert isinstance(argv, list)
    assert argv[:3] == [sys.executable, "-m", "platoon"]
    assert argv[3:] == ["--version"]
    env = captured["env"]
    assert isinstance(env, dict)
    assert env["PLATOON_TEST_FLAG"] == "1"
    assert str(cli.SRC) in env["PYTHONPATH"].split(os.pathsep)


def test_support_env_helpers_prefix_src_without_recursing(monkeypatch, tmp_path):
    import os

    from tests.support import cli

    monkeypatch.setenv("PYTHONPATH", "tail-entry")
    for name in ("process_env", "src_env", "cli_env"):
        env = getattr(cli, name)(extra={"PLATOON_TEST_FLAG": "1"})
        parts = env["PYTHONPATH"].split(os.pathsep)
        assert parts[0] == str(cli.SRC)
        assert "tail-entry" in parts
        assert env["PLATOON_TEST_FLAG"] == "1"

    repo_parts = cli.repo_env()["PYTHONPATH"].split(os.pathsep)
    assert repo_parts[:2] == [str(cli.SRC), str(cli.REPO)]

    completed = cli.run_cli(["--version"], cwd=tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.startswith("platoon ")


def test_wait_for_approval_polls_and_forwards_the_token(monkeypatch):
    from tests.support import http

    pages = [
        (200, {"total": 0, "approvals": []}),
        (200, {"total": 1, "approvals": [{"id": "t1"}]}),
    ]
    calls: list[tuple[str, str | None]] = []

    def fake_request(url, *, token=None, **_kwargs):
        calls.append((url, token))
        return pages.pop(0)

    monkeypatch.setattr(http, "request_json", fake_request)
    assert http.wait_for_approval("http://example", token="secret", interval=0)["id"] == "t1"
    assert calls == [("http://example/approvals", "secret")] * 2


def test_wait_for_approval_times_out_with_no_pending_item(monkeypatch):
    from tests.support import http

    monkeypatch.setattr(http, "request_json", lambda *_a, **_k: (200, {"total": 0, "approvals": []}))
    with pytest.raises(AssertionError, match="等待审批任务超时"):
        http.wait_for_approval("http://example", timeout=0.01, interval=0)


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
