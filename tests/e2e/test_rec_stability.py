"""第 8 节 回放稳定性扩展（F-REC-002）：并发、断连与可重入。

这些用例只通过 ``platoon.api`` 的公开契约工作，不 import 内部模块；回放期间
传入一个“禁止调用”的模型，顺带守住回放不触碰真实模型。
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from tests.e2e.harness import ERR_INVALID_RECORDING, WAIT, expect_error, stop_org, turn

pytestmark = pytest.mark.mvp


class _ForbiddenModel:
    def next_turn(self, role: str, observation: Any) -> dict[str, Any]:
        raise AssertionError(f"回放不应调用模型：{role}")


def _record_run(org, model, tmp_path: Path) -> tuple[Path, list[str]]:
    """跑一次最小闭环并导出录制：下发 → 委派 → 交付 → 验收 → 交回人类。"""
    model.script(
        "pm",
        turn("delegate", to="dev", goal="写代码", acceptance="能跑"),
        WAIT,
        turn("accept"),
        turn("deliver", status="success", artifact="release-1"),
    )
    model.script("dev", turn("deliver", status="success", artifact="login.py"))
    root = org.submit("交付登录功能", "可以登录", to="pm")
    org.wait_task(root, "succeeded")
    return org.export_recording(tmp_path / "run.rec"), [root, *org.task(root)["children"]]


def _snapshot(org, task_ids: list[str]) -> dict[str, dict[str, Any]]:
    fields = ("state", "issuer", "assignee", "result", "failure_reason", "rejections", "children")
    return {task_id: {field: org.task(task_id)[field] for field in fields} for task_id in task_ids}


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_t_concurrent_replays_of_one_recording_are_isolated(
    api, launch, model, tmp_path: Path
) -> None:
    """同一份录制被多个线程同时回放时，各自得到独立且一致的结局。"""
    org = launch()
    path, task_ids = _record_run(org, model, tmp_path)
    expected = _snapshot(org, task_ids)

    workers = 4
    barrier = threading.Barrier(workers)

    def replay_once() -> dict[str, dict[str, Any]]:
        barrier.wait(timeout=10)
        replayed = api.replay(path, model=_ForbiddenModel())
        try:
            return _snapshot(replayed, task_ids)
        finally:
            stop_org(replayed)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda _: replay_once(), range(workers)))

    assert results == [expected] * workers
    assert path.exists(), "并发回放不应移动或删除源录制"


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_u_replay_and_compare_can_run_concurrently(api, launch, model, tmp_path: Path) -> None:
    """回放与回放对比同时读同一份录制时互不污染。"""
    org = launch()
    path, task_ids = _record_run(org, model, tmp_path)
    expected = _snapshot(org, task_ids)

    def do_replay():
        replayed = api.replay(path, model=_ForbiddenModel())
        try:
            return _snapshot(replayed, task_ids)
        finally:
            stop_org(replayed)

    with ThreadPoolExecutor(max_workers=2) as pool:
        replay_future = pool.submit(do_replay)
        compare_future = pool.submit(api.compare, path)
        replayed = replay_future.result(timeout=30)
        compared = compare_future.result(timeout=30)

    assert replayed == expected
    assert compared["changed"] is False
    assert compared["differences"] == []
    assert compared["human_actions"]["applied"] == compared["human_actions"]["recorded"]
    assert compared["baseline"]["tasks"] == compared["candidate"]["tasks"]


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_v_replay_rejects_a_recording_truncated_when_the_producer_disconnects(
    api, launch, model, tmp_path: Path
) -> None:
    """生产端在写入中途断连留下的半份 JSON 应报 invalid_recording，而不是 traceback。"""
    org = launch()
    path, task_ids = _record_run(org, model, tmp_path)
    payload = path.read_text(encoding="utf-8")
    partial = tmp_path / "partial.rec"
    partial.write_text(payload[: max(1, len(payload) // 2)], encoding="utf-8")

    error = expect_error(lambda: api.replay(partial, model=_ForbiddenModel()), ERR_INVALID_RECORDING)
    assert "JSON" in (getattr(error, "reason", "") or "")

    # 生产端重连后原子替换为完整录制，同一路径恢复可回放。
    repaired = tmp_path / "reconnected.rec"
    staging = tmp_path / "reconnected.tmp"
    staging.write_text(payload, encoding="utf-8")
    staging.replace(repaired)
    replayed = api.replay(repaired, model=_ForbiddenModel())
    try:
        assert _snapshot(replayed, task_ids) == _snapshot(org, task_ids)
    finally:
        stop_org(replayed)
