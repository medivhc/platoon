"""跨测试目录共用的路径、环境与子进程工具。

CLI、契约、验收和发布用例都需要用真实子进程驱动产品。这里集中维护
``PYTHONPATH`` 拼接、``python -m platoon`` 调用、临时文件写入与进程收尾，
避免每个测试文件各复制一份。辅助函数只负责准备运行环境，不包含断言语义。
"""

from __future__ import annotations

import os
import queue
import signal
import socket
import subprocess
import sys
import threading
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"


def process_env(
    *,
    extra: Mapping[str, str] | None = None,
    platoon_python: bool = False,
) -> dict[str, str]:
    """复制当前环境并按需补充变量，不触碰 ``PYTHONPATH``。"""
    env = os.environ.copy()
    if platoon_python:
        # 让仓库脚本使用当前测试解释器，避免用户机器上 .venv 与 CI 解释器不一致。
        env.setdefault("PLATOON_PYTHON", sys.executable)
    if extra:
        env.update(extra)
    return env


def env_with_pythonpath(
    *paths: Path,
    extra: Mapping[str, str] | None = None,
    platoon_python: bool = False,
) -> dict[str, str]:
    """复制当前环境，把 ``paths`` 依次前置到 ``PYTHONPATH``。"""
    env = process_env(extra=extra, platoon_python=platoon_python)
    entries = [str(path) for path in paths]
    existing = env.get("PYTHONPATH")
    if existing:
        entries.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(entries)
    return env


def src_env(
    *,
    extra: Mapping[str, str] | None = None,
    platoon_python: bool = False,
) -> dict[str, str]:
    """只把 ``src`` 放进 ``PYTHONPATH``，用于 ``python -m platoon``。"""
    return env_with_pythonpath(SRC, extra=extra, platoon_python=platoon_python)


def repo_env(
    *,
    extra: Mapping[str, str] | None = None,
    platoon_python: bool = False,
) -> dict[str, str]:
    """把 ``src`` 和仓库根目录放进 ``PYTHONPATH``，用于运行仓库脚本。"""
    return env_with_pythonpath(SRC, REPO, extra=extra, platoon_python=platoon_python)


def run_cli(
    args: Sequence[str],
    *,
    cwd: Path,
    input_text: str | None = None,
    timeout: float = 120,
    env_extra: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """以 ``python -m platoon`` 运行 CLI，返回完整子进程结果。"""
    return run_command(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd,
        input_text=input_text,
        timeout=timeout,
        env=src_env(extra=env_extra),
    )


def run_command(
    args: Sequence[str],
    *,
    cwd: Path = REPO,
    input_text: str | None = None,
    timeout: float = 120,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """运行任意命令；``env=None`` 表示继承当前进程环境。"""
    return subprocess.run(
        list(args),
        cwd=cwd,
        env=None if env is None else dict(env),
        input=input_text,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def run_python(
    script: Path,
    args: Sequence[str] = (),
    *,
    cwd: Path = REPO,
    timeout: float = 120,
) -> subprocess.CompletedProcess[str]:
    """用当前解释器运行仓库内脚本，并把 ``src``/仓库根加入 ``PYTHONPATH``。"""
    return run_command(
        [sys.executable, str(script), *args],
        cwd=cwd,
        timeout=timeout,
        env=repo_env(),
    )


def write_text(path: Path, text: str, *, parents: bool = False) -> Path:
    """写入 UTF-8 文本并返回路径，供测试内联构造 Spec/录制。"""
    if parents:
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def project_version() -> str:
    """读取 ``pyproject.toml`` 中声明的项目版本。"""
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])


def assert_no_traceback(result: subprocess.CompletedProcess[str]) -> None:
    """CLI 的任何路径都不应把 Python traceback 漏给用户。"""
    assert "Traceback" not in result.stderr, result.stderr


def free_port() -> int:
    """向内核要一个空闲端口，避免固定端口在并行测试中冲突。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def readline_with_timeout(stream: Any, *, timeout: float) -> str:
    """从管道读一行，带超时；兼容 Windows 上 select 不支持管道的事实。"""
    lines: queue.Queue[str] = queue.Queue(maxsize=1)
    threading.Thread(target=lambda: lines.put(stream.readline()), daemon=True).start()
    try:
        return lines.get(timeout=timeout)
    except queue.Empty:
        return ""


def stderr_when_stopped(proc: subprocess.Popen[str]) -> str:
    """停止子进程并返回它已经写出的 stderr，用于启动失败诊断。"""
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    assert proc.stderr is not None
    return proc.stderr.read()


def stop_process(proc: subprocess.Popen[str]) -> None:
    """优雅停止服务进程：POSIX 发 SIGINT，Windows 用 terminate。"""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        proc.terminate()
    else:
        proc.send_signal(signal.SIGINT)
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)
