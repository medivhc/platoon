"""PLATOON_PENDING=xfail 只放过"未实现"，不放过真正的失败。"""

from __future__ import annotations

import pytest

pytest_plugins = ["pytester"]

SAMPLE = """
def test_not_implemented():
    raise NotImplementedError("还没做")

def test_real_failure():
    assert 1 == 2

def test_passes():
    assert True
"""


@pytest.fixture
def run_sample(pytester, monkeypatch):
    pytester.makepyfile(test_sample=SAMPLE)

    def _run(pending: str | None):
        if pending is None:
            monkeypatch.delenv("PLATOON_PENDING", raising=False)
        else:
            monkeypatch.setenv("PLATOON_PENDING", pending)
        return pytester.runpytest_inprocess("-p", "tests.e2e.conftest")

    return _run


def test_ci_mode_turns_only_not_implemented_into_xfail(run_sample):
    result = run_sample("xfail")
    result.assert_outcomes(passed=1, failed=1, xfailed=1)


def test_local_mode_keeps_every_red_visible(run_sample):
    result = run_sample(None)
    result.assert_outcomes(passed=1, failed=2)
