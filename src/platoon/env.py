"""环境变量读取：优先使用 PLTN_ 前缀，并兼容既有 PLATOON_ 配置。

I2 跨项目约定新配置使用 ``PLTN_``（platoon-native）前缀；既有用户与脚本大量使用
``PLATOON_``，因此两者都接受，且同一变量同时存在时以 ``PLTN_`` 为准。
"""

from __future__ import annotations

import os


def get_env(name: str, default: str | None = None) -> str | None:
    """读取 ``PLTN_<name>``，缺失时回退 ``PLATOON_<name>`` 与默认值。"""
    for prefix in ("PLTN", "PLATOON"):
        value = os.environ.get(f"{prefix}_{name}")
        if value is not None:
            return value
    return default


def has_pltn_env() -> bool:
    """当前环境是否设置了任一 ``PLTN_TRACE*`` 变量（用于 tracekit 配置前缀）。"""
    return any(key.startswith("PLTN_TRACE") for key in os.environ)
