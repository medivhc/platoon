"""e2e 夹具。

典型用法：

    def test_xxx(spec, model, launch):
        spec.role(...)                       # 1. 调整组织声明（默认是 mvp_org）
        model.script("dev", turn(...))       # 2. 写好各角色的回合脚本
        org = launch()                       # 3. 启动；测试结束自动 stop
        tid = org.submit(...)
        org.wait_task(tid, "succeeded")
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.e2e.harness import (
    OrgHarness,
    OrgSpec,
    PlatoonNotImplemented,
    ScriptedModel,
    load_api,
    mvp_org,
)

# ---------------------------------------------------------------------------
# 未实现 = 待办，不是失败
#
# 设置环境变量 PLATOON_PENDING=xfail 时（CI 默认如此），因"功能未实现"而失败的用例
# 记为 xfail，其它任何原因的失败照常失败。本地做 TDD 时不设置，红灯照常显示。
# "功能未实现"指：抛出 PlatoonNotImplemented（platoon.api 不存在），
# 或实现代码对尚未实现的部分抛出 NotImplementedError。
# ---------------------------------------------------------------------------
PENDING_EXCEPTIONS = (PlatoonNotImplemented, NotImplementedError)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if os.environ.get("PLATOON_PENDING") != "xfail":
        return
    pending = call.excinfo is not None and call.excinfo.errisinstance(PENDING_EXCEPTIONS)
    if report.when in ("setup", "call") and pending:
        report.outcome = "skipped"
        report.wasxfail = f"未实现：{call.excinfo.value}"


@pytest.fixture
def api():
    return load_api()


@pytest.fixture
def spec() -> OrgSpec:
    """默认组织声明，可在用例里继续修改。"""
    return mvp_org()


@pytest.fixture
def model() -> ScriptedModel:
    return ScriptedModel()


@pytest.fixture
def record_dir(tmp_path: Path) -> Path:
    d = tmp_path / "recordings"
    d.mkdir()
    return d


@pytest.fixture
def launch(api, spec, model, record_dir, tmp_path) -> Callable[..., OrgHarness]:
    """启动组织的工厂；同一用例内启动的组织都会在结束时停止。"""
    started: list[OrgHarness] = []

    def _launch(custom_spec: OrgSpec | None = None) -> OrgHarness:
        path = (custom_spec or spec).write(tmp_path / "org.yaml")
        org = OrgHarness(api.launch(path, model=model, record_dir=record_dir))
        started.append(org)
        return org

    yield _launch

    for org in started:
        with contextlib.suppress(Exception):  # 清理阶段不掩盖用例本身的失败
            org.stop()
