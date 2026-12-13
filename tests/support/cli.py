"""用真实子进程驱动 CLI 的共享入口。"""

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


def src_env(*, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """复制当前环境，只把 ``src`` 前置到 ``PYTHONPATH``。"""
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")
    if extra:
        env.update(extra)
    return env


def process_env(*, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """``src_env`` 的兼容别名，供 HTTP 服务进程等共享工具调用。"""
    return src_env(extra=extra)


def repo_env(*, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """把 ``src`` 和仓库根目录都放进 ``PYTHONPATH``，用于运行仓库脚本。"""
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    entries = [str(SRC), str(REPO)]
    if existing:
        entries.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(entries)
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


def json_result(result: subprocess.CompletedProcess[str]) -> Any:
    """``json_stdout`` 的兼容别名。"""
    return json_stdout(result)


def assert_no_traceback(result: subprocess.CompletedProcess[str]) -> None:
    """错误路径不应把 Python traceback 泄露给用户。"""
    assert "Traceback" not in result.stderr, result.stderr


def readline(stream: Any, *, timeout: float) -> str:
    """从管道读一行，带超时；兼容 Windows 上 select 不支持管道的事实。"""
    lines: queue.Queue[str] = queue.Queue(maxsize=1)
    threading.Thread(target=lambda: lines.put(stream.readline()), daemon=True).start()
    try:
        return lines.get(timeout=timeout)
    except queue.Empty:
        return ""


def free_port() -> int:
    """分配一个当前空闲的回环端口。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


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


def project_version(root: Path = REPO) -> str:
    """读取 ``pyproject.toml`` 中声明的项目版本。"""
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])


def run_python(
    script: Path,
    args: Sequence[str] = (),
    *,
    cwd: Path = REPO,
    timeout: float = 120,
) -> subprocess.CompletedProcess[str]:
    """用当前解释器运行仓库内脚本，并让脚本能 import 仓库 ``src``。"""
    return run_command(
        [sys.executable, str(script), *args],
        cwd=cwd,
        timeout=timeout,
        env=repo_env(),
    )
