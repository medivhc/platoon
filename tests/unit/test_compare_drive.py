"""回放对比的静止判定（F-REC-003 稳定性守护）。

W-73 复测记录过一条与整套用例并发有关的偶发失败：``compare()`` 在调度器刚
启动、首个 tick 还没有注入录制中的人类操作时就判定“已静止”，导致候选运行
少执行了边界动作。这里用可控的假调度器复现那个时序，不依赖真实线程竞争：

- 调度器始终“空闲”；
- 录制中的第一个人类操作在 ``after_seq=0`` 已经到期，但延迟一段时间才被
  回放线程消费；
- 修复前 ``_drive_to_rest()`` 只看空闲时间，约 20ms 就会返回；
- 修复后必须等到到期的人类操作不再挂起。
"""

from __future__ import annotations

import time

from platoon.compare import _drive_to_rest


class _IdleScheduler:
    error = None

    def is_idle(self) -> bool:
        return True


class _Recorder:
    def __init__(self, seq: int = 0) -> None:
        self._seq = seq

    def current_seq(self) -> int:
        return self._seq


class _DelayedReplayActionOrg:
    """模拟“人类操作已到期、但 tick 尚未消费”的回放句柄。"""

    def __init__(self, *, delay_s: float, next_seq: int | None = 0, current_seq: int = 0) -> None:
        self.scheduler = _IdleScheduler()
        self.recorder = _Recorder(current_seq)
        self._due_at = time.monotonic() + delay_s
        self._next_seq = next_seq
        self.applied = False

    def next_replay_action_seq(self) -> int | None:
        if self._next_seq is None:
            return None
        if time.monotonic() < self._due_at:
            return self._next_seq
        self.applied = True
        return None


def test_drive_to_rest_waits_for_a_due_replay_action() -> None:
    org = _DelayedReplayActionOrg(delay_s=0.1)

    _drive_to_rest(org, timeout=2.0)

    assert org.applied is True, "静止判定在到期的人类操作注入前返回了"


def test_drive_to_rest_returns_when_next_action_is_beyond_current_seq() -> None:
    # 候选运行提前失败时，后续人类操作的 after_seq 可能永远无法到达；此时
    # 不能无限等待，仍应在调度器稳定空闲后返回。
    org = _DelayedReplayActionOrg(delay_s=10.0, next_seq=5, current_seq=0)

    started = time.monotonic()
    _drive_to_rest(org, timeout=2.0)

    assert time.monotonic() - started < 0.5
    assert org.applied is False
