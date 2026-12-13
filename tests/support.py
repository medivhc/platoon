"""跨测试目录共用的路径、环境、子进程与 HTTP 工具。"""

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
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"


def process_env(*, extra: Mapping[str, str] | None = None, platoon_python: bool = False) -> dict[str, str]:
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


def src_env(*, extra: Mapping[str, str] | None = None, platoon_python: bool = False) -> dict[str, str]:
    return env_with_pythonpath(SRC, extra=extra, platoon_python=platoon_python)


def repo_env(*, extra: Mapping[str, str] | None = None, platoon_python: bool = False) -> dict[str, str]:
    return env_with_pythonpath(SRC, REPO, extra=extra, platoon_python=platoon_python)


def cli_env(*, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    return src_env(extra=extra, platoon_python=True)


def run_cli(
    args: Sequence[str],
    *,
    cwd: Path,
    input_text: str | None = None,
    timeout: float = 120,
    env_extra: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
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
    return run_command([sys.executable, str(script), *args], cwd=cwd, timeout=timeout, env=repo_env())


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
    if isinstance(result, subprocess.CompletedProcess):
        assert result.returncode == 0, result.stderr
        text = result.stdout
    else:
        text = str(result)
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
    return proc.stderr.read() if proc.stderr is not None else ""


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
    proc = subprocess.Popen(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd,
        env=src_env(platoon_python=True),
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
        try:
            stop_process(proc)
        finally:
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()


def request_url(
    url: str,
    *,
    method: str = "GET",
    payload: Mapping[str, Any] | None = None,
    raw: bytes | None = None,
    token: str | None = None,
    headers: Mapping[str, str] | None = None,
    timeout: float = 10,
) -> tuple[int, dict[str, str], bytes]:
    data = raw if raw is not None else (json.dumps(payload).encode("utf-8") if payload is not None else None)
    request_headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token is not None else {}), **(headers or {})}
    request = Request(url, data=data, method=method, headers=request_headers)
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read()
    except HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


def request_url(url: str, *, method: str = "GET", payload: object | None = None, raw: bytes | None = None, token: str | None = None, headers: Mapping[str, str] | None = None, timeout: float = 10) -> tuple[int, dict[str, str], bytes]:
    data = raw if raw is not None else (json.dumps(payload).encode("utf-8") if payload is not None else None)
    merged: dict[str, str] = {"Content-Type": "application/json"}
    if token is not None:
        merged["Authorization"] = f"Bearer {token}"
    if headers:
        merged.update(headers)
    req = Request(url, data=data, method=method, headers=merged)
    try:
        with urlopen(req, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read()
    except HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()
