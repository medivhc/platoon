"""公开入口：launch / replay / load_recording 与异常转换。

外部契约只有 ``tests/e2e/harness/harness.py`` 的 PlatoonAPI / OrgHandle。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .llm import LLMProvider
from .org import Org
from .recorder import Recording


def launch(
    spec_path: Path,
    *,
    model: Any,
    llm: LLMProvider | None = None,
    record_dir: Path,
) -> Org:
    """读取声明、校验、检查模型，然后启动组织。"""
    raise NotImplementedError("platoon.api.launch 尚未实现")


def replay(recording: Path, *, model: Any) -> Org:
    """同步重放一份录制，返回时已到达录制终点。"""
    raise NotImplementedError("platoon.api.replay 尚未实现")


def load_recording(recording: Path) -> Recording:
    """返回录制中的 messages / task_events / model_calls。"""
    raise NotImplementedError("platoon.api.load_recording 尚未实现")
