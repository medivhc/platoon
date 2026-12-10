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

from pathlib import Path
from typing import Callable

import pytest

from tests.e2e.harness import OrgHarness, OrgSpec, ScriptedModel, load_api, mvp_org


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
        try:
            org.stop()
        except Exception:  # 清理阶段不掩盖用例本身的失败
            pass
