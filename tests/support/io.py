"""测试里构造与改写 JSON 文件的最小工具。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_text(
    path: Path,
    text: str,
    *,
    parents: bool = False,
    ensure_parent: bool = False,
) -> Path:
    """写入 UTF-8 文本并返回路径；``parents`` / ``ensure_parent`` 都可创建父目录。"""
    if parents or ensure_parent:
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def load_json(path: Path) -> Any:
    """读取 UTF-8 JSON 文件。"""
    return json.loads(path.read_text(encoding="utf-8"))


def dump_json(path: Path, payload: Any) -> Path:
    """以 UTF-8 + 不转义中文的紧凑 JSON 写回文件，供录制篡改用例复用。"""
    return write_text(path, json.dumps(payload, ensure_ascii=False), parents=True)
