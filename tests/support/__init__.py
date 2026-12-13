"""跨测试模块共享的路径常量与子进程工具。

这里只收纳此前在多个测试文件里逐字复制的低层设施：仓库根路径、让
``python -m platoon`` 命中仓库 ``src`` 的环境、运行 CLI、写文本文件、
从管道读一行。测试意图与业务断言仍留在各自用例里。
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"


def cli_env(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """返回让 ``python -m platoon`` 优先使用仓库内 ``src`` 的环境变量。"""
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")
    if extra:
        env.update(extra)
    return env


def run_cli(
    args: Sequence[str],
    *,
    cwd: Path | None = None,
    input_text: str | None = None,
    timeout: float = 120,
    env_extra: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """执行一次真实 CLI 子进程；非零退出码原样返回，不抛异常。"""
    return subprocess.run(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd or REPO,
        env=cli_env(env_extra),
        input=input_text,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def write_text(path: Path, text: str) -> Path:
    """写入 UTF-8 文本并返回路径，便于用例把 ``_write`` 串在表达式里。"""
    path.write_text(text, encoding="utf-8")
    return path


def readline(stream: Any, *, timeout: float) -> str:
    """从管道读一行，带超时；兼容 Windows 上 select 不支持管道的事实。"""
    lines: queue.Queue[str] = queue.Queue(maxsize=1)
    threading.Thread(target=lambda: lines.put(stream.readline()), daemon=True).start()
    try:
        return lines.get(timeout=timeout)
    except queue.Empty:
        return ""


def stderr_when_stopped(proc: subprocess.Popen[str]) -> str:
    """停止仍在运行的子进程并返回其 stderr，用于启动失败诊断。"""
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    assert proc.stderr is not None
    return proc.stderr.read()
