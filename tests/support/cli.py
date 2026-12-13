"""用真实子进程驱动 CLI 的共享入口。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .io import write_text

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"


def src_env(*, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """复制当前环境，只把 ``src`` 前置到 ``PYTHONPATH``。"""
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")
    if extra:
        env.update(extra)
    return env


def run_cli(
    args: Sequence[str],
    *,
    cwd: Path,
    input_text: str | None = None,
    timeout: float = 120,
    env_extra: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """以 ``python -m platoon`` 运行 CLI，返回完整子进程结果。"""
    return subprocess.run(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd,
        env=src_env(extra=env_extra),
        input=input_text,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def write_spec(tmp_path: Path, text: str, *, name: str = "org.yaml") -> Path:
    """把内联 YAML spec 写入临时目录并返回路径。"""
    return write_text(tmp_path / name, text)


def json_stdout(result: subprocess.CompletedProcess[str]) -> Any:
    """断言命令成功并解析其 stdout JSON。"""
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)
