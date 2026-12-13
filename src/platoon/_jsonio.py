"""JSON 持久化的共享小工具。"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any


def write_json_atomic(
    target: Path,
    payload: Any,
    *,
    tmp_name: str | None = None,
    default: Callable[[Any], Any] | None = None,
) -> None:
    """写入临时文件后原子替换 ``target``，避免读到半截 JSON。

    临时文件名默认是 ``<name>.tmp``；需要避免多进程互相覆盖时由调用方传入
    带 pid 的 ``tmp_name``。
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(tmp_name or target.name + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=default),
        encoding="utf-8",
    )
    tmp.replace(target)
