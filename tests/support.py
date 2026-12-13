"""跨测试目录共用的路径、环境、子进程与 HTTP 工具。

CLI、契约、验收和发布用例都需要用真实子进程驱动产品。这里集中维护
``PYTHONPATH`` 拼接、``python -m platoon`` 调用、临时文件写入、进程收尾
与 HTTP 请求，避免每个测试文件各复制一份。
"""

from __future__ import annotations

import contextlib
import json
import os
import queue
import signal
import socket
import subprocess
import sys
import threading
import tomllib
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from typing import Any, Iterator
from urllib.error import HTTPError
from urllib.request import Request, urlopen

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"


def process_env(
    *,
    extra: Mapping[str, str] | None = None,
    platoon_python: bool = False,
) -> dict[str, str]:
    env = os.environ.copy()
    if platoon_python:
        env.setdefault("PLATOON_PYTHON", sys.executable)
    if extra:
        env.update(extra)
    return env


def env_with_pythonpath(
    *paths: Path,
    extra: Mapping[str, str] | None = None,
    platoon_python: bool = False,
) -> dict[str, str]:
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
    return env_with_pythonpath(SRC, extra=extra, platoon_python=platoon_python)


def repo_env(
    *,
    extra: Mapping[str, str] | None = None,
    platoon_python: bool = False,
) -> dict[str, str]:
    return env_with_pythonpath(SRC, REPO, extra=extra, platoon_python=platoon_python)


def cli_env(*, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """运行 CLI 子进程所需的环境。"""
    return src_env(extra=extra, platoon_python=True)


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
    return run_command(
        [sys.executable, str(script), *args],
        cwd=cwd,
        timeout=timeout,
        env=repo_env(),
    )


def write_text(path: Path, text: str, *, parents: bool = False) -> Path:
    if parents:
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def write_org_spec(tmp_path: Path, text: str, *, name: str = "org.yaml") -> Path:
    return write_text(tmp_path / name, text)


def project_version() -> str:
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])


def parse_json(result: subprocess.CompletedProcess[str] | str) -> Any:
    """解析 CLI 的 JSON 输出；兼容日志前缀与尾部空行。"""
    text = result.stdout if isinstance(result, subprocess.CompletedProcess) else result
    for line in reversed(text.splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    return {}


def assert_no_traceback(result: subprocess.CompletedProcess[str]) -> None:
    assert "Traceback" not in result.stderr, result.stderr


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def readline_with_timeout(stream: Any, *, timeout: float) -> str:
    lines: queue.Queue[str] = queue.Queue(maxsize=1)
    threading.Thread(target=lambda: lines.put(stream.readline()), daemon=True).start()
    try:
        return lines.get(timeout=timeout)
    except queue.Empty:
        return ""


def stderr_when_stopped(proc: subprocess.Popen[str]) -> str:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    assert proc.stderr is not None
    return proc.stderr.read()


def stop_process(proc: subprocess.Popen[str]) -> None:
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


@contextlib.contextmanager
def serve_cli(args: Sequence[str], *, cwd: Path) -> Iterator[str]:
    """启动 ``platoon serve``，等待 listening 行并返回 base URL。"""
    proc = subprocess.Popen(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd,
        env=src_env(),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        assert proc.stdout is not None
        line = readline_with_timeout(proc.stdout, timeout=20)
        if not line:
            raise AssertionError(f"serve 启动失败：{stderr_when_stopped(proc)}")
        info = json.loads(line)
        assert info.get("event") == "listening", info
        yield str(info["url"])
    finally:
        stop_process(proc)
        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                stream.close()


def request_url(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    raw: bytes | None = None,
    token: str | None = None,
    timeout: float = 10,
) -> tuple[int, dict[str, str], str]:
    data = raw if raw is not None else (json.dumps(payload).encode("utf-8") if payload is not None else None)
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, data=data, method=method, headers=headers)
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read().decode("utf-8")
    except HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read().decode("utf-8")


def cli_env(*, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """CLI 子进程环境：仅前置 src，供 ``python -m platoon`` 使用。"""
    return src_env(extra=extra)


def free_port() -> int:
    """向内核要一个临时空闲端口，避免固定端口并发冲突。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def parse_json(value: object) -> object:
    """解析 CLI 结果/stdout 中的 JSON；支持日志前缀，失败返回空 dict。"""
    if hasattr(value, "stdout"):
        text = getattr(value, "stdout") or ""
    else:
        text = str(value)
    for line in reversed(text.splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    return {}


def request_url(
    url: str,
    *,
    method: str = "GET",
    payload: object | None = None,
    raw: bytes | None = None,
    token: str | None = None,
    timeout: float = 10,
) -> tuple[int, dict[str, str], str]:
    """请求 URL，返回 (status, headers, body_text)，HTTP 错误也返回响应。"""
    data = raw if raw is not None else (json.dumps(payload).encode("utf-8") if payload is not None else None)
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, data=data, method=method, headers=headers)
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read().decode("utf-8")
    except HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read().decode("utf-8")


def readline_with_timeout(stream: object, *, timeout: float) -> str:
    """带超时读取一行；避免 Windows 上 select 不支持管道。"""
    lines: queue.Queue[str] = queue.Queue(maxsize=1)
    threading.Thread(target=lambda: lines.put(stream.readline()), daemon=True).start()
    try:
        return lines.get(timeout=timeout)
    except queue.Empty:
        return ""


def stderr_when_stopped(proc: subprocess.Popen[str]) -> str:
    """停止子进程并返回它已写出的 stderr，便于启动失败诊断。"""
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    return proc.stderr.read() if proc.stderr is not None else ""


def stop_process(proc: subprocess.Popen[str]) -> None:
    """优雅停止服务：POSIX 发 SIGINT，Windows 用 terminate。"""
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


@contextmanager
def serve_cli(args: Sequence[str], *, cwd: Path) -> Iterator[str]:
    """启动 ``platoon serve``，产出监听 URL，退出时收尾子进程。"""
    proc = subprocess.Popen(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd,
        env=src_env(),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        if proc.stdout is None:
            raise AssertionError("serve 子进程没有 stdout")
        line = readline_with_timeout(proc.stdout, timeout=20)
        if not line:
            raise AssertionError(f"serve 启动失败: {stderr_when_stopped(proc)}")
        info = json.loads(line)
        yield str(info["url"])
    finally:
        stop_process(proc)
        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                stream.close()


def write_org_spec(tmp_path: Path, text: str, *, name: str = "org.yaml") -> Path:
    """把内联 org spec 写到临时目录，返回路径。"""
    return write_text(tmp_path / name, text)


def assert_no_traceback(result: subprocess.CompletedProcess[str]) -> None:
    """CLI 任何路径都不应把 Python traceback 漏给用户。"""
    assert "Traceback" not in result.stderr, result.stderr


def cli_env(*, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """返回运行 ``python -m platoon`` 所需的环境变量。"""
    env = src_env(extra=extra)
    env.setdefault("PLATOON_PYTHON", sys.executable)
    return env


def free_port() -> int:
    """向内核申请一个空闲 TCP 端口，避免并行测试争用固定端口。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def parse_json(result: subprocess.CompletedProcess[str]) -> Any:
    """把 CLI 的 ``--json`` 输出解析为 Python 对象。"""
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def request_url(
    url: str,
    *,
    method: str = "GET",
    payload: Mapping[str, Any] | None = None,
    raw: bytes | None = None,
    token: str | None = None,
    timeout: float = 10,
) -> tuple[int, dict[str, str], str]:
    """请求 HTTP 端点，返回 ``(status, headers, body)``，错误状态不抛异常。"""
    data = raw if raw is not None else (json.dumps(payload).encode("utf-8") if payload is not None else None)
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, data=data, method=method, headers=headers)
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read().decode("utf-8")
    except HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read().decode("utf-8")


def readline_with_timeout(stream: Any, *, timeout: float) -> str:
    """从管道读一行，带超时；兼容 Windows 不支持 select 管道的情况。"""
    lines: queue.Queue[str] = queue.Queue(maxsize=1)
    threading.Thread(target=lambda: lines.put(stream.readline()), daemon=True).start()
    try:
        return lines.get(timeout=timeout)
    except queue.Empty:
        return ""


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


@contextlib.contextmanager
def serve_cli(args: Sequence[str], *, cwd: Path):
    """启动 ``platoon serve``，等待 JSON listening 行并 yield 服务 URL。"""
    proc = subprocess.Popen(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd,
        env=src_env(extra={"PLATOON_PYTHON": sys.executable}),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        assert proc.stdout is not None
        line = readline_with_timeout(proc.stdout, timeout=20)
        if not line:
            detail = proc.stderr.read() if proc.stderr is not None else ""
            raise AssertionError(f"HTTP 服务启动失败：{detail}")
        info = json.loads(line)
        assert info.get("event") == "listening", info
        yield info["url"]
    finally:
        try:
            stop_process(proc)
        finally:
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()


def write_org_spec(tmp_path: Path, text: str, *, name: str = "org.yaml") -> Path:
    """写入测试用 org spec 并返回路径。"""
    return write_text(tmp_path / name, text)


def assert_no_traceback(result: subprocess.CompletedProcess[str]) -> None:
    """CLI 的错误路径不得把 Python traceback 暴露给用户。"""
    assert "Traceback" not in result.stderr, result.stderr
