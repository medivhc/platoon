"""通过真实子进程运行 ``python -m platoon``，以及测试输入文件的写入工具。"""

from __future__ import annotations

import json
import os
import queue
import socket
import subprocess
import sys
import threading
import tomllib
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"


def process_env(*, extra: dict[str, str] | None = None) -> dict[str, str]:
    """在继承环境上把仓库 ``src`` 放到 ``PYTHONPATH`` 最前面。"""
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")
    if extra:
        env.update(extra)
    return env


def run_cli(
    args: list[str],
    *,
    cwd: Path,
    input_text: str | None = None,
    timeout: float = 120,
    env_extra: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """以子进程运行 CLI；``cwd`` 必填，确保用例在各自临时目录里落盘。"""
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


def write_text(path: Path, text: str, *, ensure_parent: bool = False) -> Path:
    if ensure_parent:
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def write_spec(directory: Path, text: str, *, name: str = "org.yaml") -> Path:
    """把组织声明写到 ``directory`` 下，返回路径。"""
    return write_text(directory / name, text)


def json_result(result: subprocess.CompletedProcess[str]) -> Any:
    """断言命令成功，并解析它的 JSON 输出。"""
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def assert_no_traceback(result: subprocess.CompletedProcess[str]) -> None:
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
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def stderr_when_stopped(proc: subprocess.Popen[str]) -> str:
    """停掉启动失败的服务进程，返回它的 stderr 便于断言信息。"""
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    assert proc.stderr is not None
    return proc.stderr.read()


def project_version(root: Path = REPO) -> str:
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])
