"""用真实子进程驱动 CLI、运行仓库脚本与共享断言的最小工具集。"""

from __future__ import annotations

import json
import os
import queue
import socket
import subprocess
import sys
import threading
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .io import write_text

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"


def free_port() -> int:
    """返回一个当前空闲的本机 TCP 端口，用于端口被占用/连不上的用例。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def env_with_pythonpath(
    *paths: Path,
    extra: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """复制当前环境，把 ``paths`` 依次前置到 ``PYTHONPATH``。"""
    env = os.environ.copy()
    entries = [str(path) for path in paths]
    existing = env.get("PYTHONPATH")
    if existing:
        entries.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(entries)
    if extra:
        env.update(extra)
    return env


def process_env(*, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """在继承环境上把仓库 ``src`` 放到 ``PYTHONPATH`` 最前面。"""
    return env_with_pythonpath(SRC, extra=extra)


def src_env(*, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """只把 ``src`` 放进 ``PYTHONPATH``，用于 ``python -m platoon``。"""
    return process_env(extra=extra)


def cli_env(*, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """``process_env`` 的兼容别名；CLI 子进程只需要 ``src``。"""
    return process_env(extra=extra)


def repo_env(*, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """把 ``src`` 和仓库根目录都放进 ``PYTHONPATH``，用于运行仓库脚本。"""
    return env_with_pythonpath(SRC, REPO, extra=extra)


# 旧调用点使用 ``process_env`` / ``cli_env`` 这两个名字；语义与 ``src_env`` 相同。
def process_env(*, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """返回让 ``python -m platoon`` 命中仓库 ``src`` 的环境。"""
    return src_env(extra=extra)


def cli_env(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """返回让 ``python -m platoon`` 命中仓库 ``src`` 的环境。"""
    return src_env(extra=extra)


def run_cli(
    args: Sequence[str],
    *,
    cwd: Path | None = None,
    input_text: str | None = None,
    timeout: float = 120,
    env_extra: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """以 ``python -m platoon`` 运行 CLI，返回完整子进程结果。"""
    return subprocess.run(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd or REPO,
        env=src_env(extra=env_extra),
        input=input_text,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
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


def run_cli(
    args: Sequence[str],
    *,
    cwd: Path = REPO,
    input_text: str | None = None,
    timeout: float = 120,
    env_extra: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """以子进程运行 ``python -m platoon``；``cwd`` 默认为仓库根目录。"""
    return subprocess.run(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd,
        env=process_env(extra=env_extra),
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


def write_spec(directory: Path, text: str, *, name: str = "org.yaml") -> Path:
    """把内联 YAML spec 写入目录并返回路径。"""
    return write_text(directory / name, text)


def json_stdout(result: subprocess.CompletedProcess[str]) -> Any:
    """断言命令成功并解析其 stdout JSON。"""
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def json_result(result: subprocess.CompletedProcess[str]) -> Any:
    """``json_stdout`` 的兼容别名。"""
    return json_stdout(result)


def assert_no_traceback(result: subprocess.CompletedProcess[str]) -> None:
    """错误路径必须给出稳定错误码与提示，而不是泄露 traceback。"""
    assert "Traceback" not in result.stderr, result.stderr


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


def free_port() -> int:
    """返回一个当前空闲的本地端口。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def project_version() -> str:
    """读取 ``pyproject.toml`` 中声明的项目版本。"""
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])
