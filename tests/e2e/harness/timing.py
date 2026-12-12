"""测试时间缩放。

CI 机器可能被多个任务挤占，固定的亚秒级阈值容易变成不稳定用例。这里把
"测试里希望等待多久"与"机器实际需要多久"分开：用例继续写基准秒数，运行时
用 ``PLATOON_TEST_TIME_SCALE`` 统一放大或缩小。

默认值为 1.0，不改变本地与 CI 的现有行为。仅影响测试侧的等待与监督阈值，
不进入被测系统的实现。
"""

from __future__ import annotations

import math
import os

ENV = "PLATOON_TEST_TIME_SCALE"
DEFAULT_SCALE = 1.0


def time_scale() -> float:
    """读取并校验时间缩放系数；未设置时返回 1.0。"""
    raw = os.environ.get(ENV)
    if raw is None or not raw.strip():
        return DEFAULT_SCALE
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{ENV} 必须是正数，实际为 {raw!r}") from None
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{ENV} 必须是有限正数，实际为 {raw!r}")
    return value


def scaled(seconds: float) -> float:
    """把测试里的基准秒数换算成当前环境下的实际秒数。"""
    if seconds < 0:
        raise ValueError(f"秒数不能为负：{seconds!r}")
    return seconds * time_scale()
