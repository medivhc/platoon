"""内部 I/O 小工具：把 JSON 快照原子地写盘。

录制导出与成员状态落盘都需要“先写临时文件、再整体替换”，否则并发读者可能
读到半个文件。两处实现只差临时文件名，统一放在这里。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_json_atomic(
    path: Path,
    payload: Any,
    *,
    indent: int | None = 2,
    default: Any = None,
    tmp_name: str | None = None,
) -> Path:
    """写出 ``payload`` 并原子替换 ``path``；返回最终路径。

    ``tmp_name`` 允许调用方沿用带 pid 的临时文件名（成员状态就是这样避免并发
    写入互相覆盖的），默认是同目录下的 ``<name>.tmp``。
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(tmp_name or target.name + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=indent, default=default),
        encoding="utf-8",
    )
    tmp.replace(target)
    return target
