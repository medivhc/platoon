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

from tests.e2e.harness import (
    ERR_INVALID_RECORDING,
    WAIT,
    ForbiddenModel,
    expect_error,
    stop_org,
    turn,
)

pytestmark = pytest.mark.mvp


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
        replayed = api.replay(path, model=ForbiddenModel())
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
        replayed = api.replay(path, model=ForbiddenModel())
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

    error = expect_error(lambda: api.replay(partial, model=ForbiddenModel()), ERR_INVALID_RECORDING)
    assert "JSON" in (getattr(error, "reason", "") or "")

    # 生产端重连后原子替换为完整录制，同一路径恢复可回放。
    repaired = tmp_path / "reconnected.rec"
    staging = tmp_path / "reconnected.tmp"
    staging.write_text(payload, encoding="utf-8")
    staging.replace(repaired)
    replayed = api.replay(repaired, model=ForbiddenModel())
    try:
        assert _snapshot(replayed, task_ids) == _snapshot(org, task_ids)
    finally:
        stop_org(replayed)


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable(
    api, launch, model, tmp_path: Path
) -> None:
    """长稳回归：连续 128 轮完整任务闭环，断线半写后重连恢复仍可确定性回放。"""
    cycles = 128
    pm_script: list[dict[str, Any]] = []
    for _ in range(cycles):
        pm_script.extend(
            [
                turn("delegate", to="dev", goal="写代码", acceptance="能跑"),
                WAIT,
                turn("accept"),
                turn("deliver", status="success", artifact="login.py"),
            ]
        )
    model.script("pm", *pm_script)
    model.script(
        "dev",
        *[turn("deliver", status="success", artifact="login.py") for _ in range(cycles)],
    )

    org = launch()
    roots: list[str] = []
    for index in range(cycles):
        root = org.submit(f"交付登录功能 {index}", "可以登录", to="pm")
        org.wait_task(root, "succeeded")
        roots.append(root)

    assert len(roots) == len(set(roots)) == cycles
    all_task_ids: list[str] = []
    for root in roots:
        task = org.task(root)
        assert task["state"] == "succeeded"
        assert task["result"] == {"artifact": "login.py"}
        assert len(task["children"]) == 1
        child_id = task["children"][0]
        child = org.task(child_id)
        assert child["state"] == "succeeded"
        assert child["assignee"] == "dev"
        all_task_ids.extend([root, child_id])
    assert len(all_task_ids) == cycles * 2
    assert org.supervisor()["state"] == "normal"

    expected = _snapshot(org, all_task_ids)
    path = org.export_recording(tmp_path / "soak.rec")
    payload = path.read_text(encoding="utf-8")

    # 生产端断连留下截断文件：必须报 invalid_recording，重连原子替换后恢复可回放。
    interrupted = tmp_path / "soak-interrupted.rec"
    interrupted.write_text(payload[: max(1, len(payload) // 2)], encoding="utf-8")
    expect_error(lambda: api.replay(interrupted, model=ForbiddenModel()), ERR_INVALID_RECORDING)
    staging = tmp_path / "soak-reconnected.tmp"
    staging.write_text(payload, encoding="utf-8")
    staging.replace(interrupted)

    replayed = api.replay(interrupted, model=ForbiddenModel())
    try:
        assert _snapshot(replayed, all_task_ids) == expected
    finally:
        stop_org(replayed)
