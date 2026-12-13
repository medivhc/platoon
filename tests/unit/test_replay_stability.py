"""回放稳定性：时钟跳变与真实停顿（F-REC-002）。

回放/对比用“等待调度器静止”的轮询循环推进。真实机器上系统时间可能被人工调整、
被虚拟化环境暂停后跳变；这些场景不应把仍在推进的回放误判为超时。这里用可控的
假时钟复现跳变，不依赖真实 ``sleep`` 或线程竞争。
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import pytest

from platoon.compare import _drive_to_rest, compare
from platoon.errors import ERR_REPLAY_DIVERGED, PlatoonError
from platoon.recorder import load_recording
from platoon.replay import Replayer

pytestmark = [pytest.mark.mvp, pytest.mark.feature("F-REC-002")]


class _JumpClock:
    """第一次取时返回 0，之后跳到指定时刻；``sleep`` 只推进假时间。"""

    def __init__(self, *, jump_to: float, step: float = 0.005) -> None:
        self._calls = 0
        self._now = 0.0
        self._jump_to = jump_to
        self._step = step

    def monotonic(self) -> float:
        self._calls += 1
        if self._calls == 2:
            self._now = self._jump_to
        return self._now

    def sleep(self, seconds: float) -> None:
        self._now += min(seconds, self._step)


class _Scheduler:
    def __init__(self, *, idle: bool) -> None:
        self.error: BaseException | None = None
        self._idle = idle

    def is_idle(self) -> bool:
        return self._idle


class _Recorder:
    def __init__(self, seq: int) -> None:
        self._seq = seq

    def current_seq(self) -> int:
        return self._seq


class _Org:
    """只实现 _drive_to_end / _drive_to_rest 需要的最小接口。"""

    def __init__(
        self,
        *,
        idle: bool,
        seq: int = 0,
        actions_done: bool = True,
        next_seq: int | None = None,
    ) -> None:
        self.scheduler = _Scheduler(idle=idle)
        self.recorder = _Recorder(seq)
        self._actions_done = actions_done
        self._next_seq = next_seq

    def replay_actions_done(self) -> bool:
        return self._actions_done

    def next_replay_action_seq(self) -> int | None:
        return self._next_seq


class _Model:
    def __init__(self, remaining: int = 0) -> None:
        self._remaining = remaining

    def remaining(self) -> int:
        return self._remaining

    @property
    def misses(self) -> int:
        return 0

    @property
    def first_miss_role(self) -> str | None:
        return None


def _install_clock(monkeypatch: pytest.MonkeyPatch, clock: _JumpClock) -> None:
    monkeypatch.setattr("platoon._timing.now", clock.monotonic)
    monkeypatch.setattr("platoon._timing.sleep", clock.sleep)


def _drive_to_end(org: Any, model: Any, timeout: float) -> None:
    Replayer({})._drive_to_end(org, model, timeout=timeout)


def test_drive_to_end_survives_a_forward_clock_jump(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = _JumpClock(jump_to=3600.0)
    _install_clock(monkeypatch, clock)

    _drive_to_end(_Org(idle=True), _Model(remaining=0), timeout=1.0)

    assert clock._calls >= 2


def test_drive_to_end_survives_a_backward_clock_jump(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = _JumpClock(jump_to=-3600.0)
    _install_clock(monkeypatch, clock)

    _drive_to_end(_Org(idle=True), _Model(remaining=0), timeout=1.0)


def test_drive_to_end_still_times_out_without_progress(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = _JumpClock(jump_to=0.0, step=0.01)
    _install_clock(monkeypatch, clock)

    with pytest.raises(PlatoonError) as caught:
        _drive_to_end(_Org(idle=False), _Model(remaining=5), timeout=0.05)

    assert caught.value.code == ERR_REPLAY_DIVERGED
    assert "限定时间" in (caught.value.reason or "")


def test_drive_to_rest_survives_a_forward_clock_jump(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = _JumpClock(jump_to=3600.0)
    _install_clock(monkeypatch, clock)

    _drive_to_rest(_Org(idle=True), timeout=1.0)

    assert clock._calls >= 2


def test_loaded_recording_survives_the_source_file_disconnecting(tmp_path: Path) -> None:
    """录制加载完成后源文件消失（存储断连）不应影响内存中的回放。"""
    source = Path(__file__).resolve().parents[2] / "examples" / "demo" / "run.json"
    recording = tmp_path / "run.rec"
    recording.write_bytes(source.read_bytes())
    loaded = load_recording(recording)
    recording.unlink()

    org = Replayer(loaded).run()
    try:
        assert org.task("t1")["state"] == "succeeded"
    finally:
        org.stop()


def test_replay_and_compare_clean_up_temporary_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """一次性的回放/对比不应在临时目录留下 ``platoon-replay-*`` 垃圾。"""
    # 共享 /tmp 下可能有并发测试同时创建同类目录；把本用例的临时目录隔离出来。
    isolated_tmp = tmp_path / "tmp"
    isolated_tmp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(isolated_tmp))

    source = Path(__file__).resolve().parents[2] / "examples" / "demo" / "run.json"
    recording = tmp_path / "run.rec"
    recording.write_bytes(source.read_bytes())

    pattern = ("platoon-replay-*", "platoon-compare-*")
    before = {path for name in pattern for path in Path(tempfile.gettempdir()).glob(name)}

    org = Replayer(load_recording(recording)).run()
    org.stop()
    result = compare(recording)
    assert result["changed"] is False

    after = {path for name in pattern for path in Path(tempfile.gettempdir()).glob(name)}
    assert after == before
