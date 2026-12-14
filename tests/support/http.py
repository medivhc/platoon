"""HTTP 探测与 ``platoon serve`` 子进程：CLI、契约与验收用例共用的工具。"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from http.client import HTTPMessage
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from tests.support.cli import free_port as free_port
from tests.support.cli import process_env, readline, stderr_when_stopped


def free_port() -> int:
    """返回一个当前空闲的本机 TCP 端口，用于端口被占用/连不上的用例。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class NoRedirect(HTTPRedirectHandler):
    """禁止 urllib 自动跟随 302，便于断言邀请接受页的重定向本身。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


def request_raw(
    url: str,
    *,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    follow_redirects: bool = True,
) -> tuple[int, HTTPMessage, bytes]:
    """发一次请求，返回 ``(状态码, 响应头, 原始响应体)``；错误状态也照常返回。"""
    request = Request(url, data=data, method=method, headers=headers or {})
    opener = urlopen if follow_redirects else build_opener(NoRedirect).open
    try:
        with opener(request, timeout=10) as response:
            return int(response.status), response.headers, response.read()
    except HTTPError as exc:
        return int(exc.code), exc.headers, exc.read()


def request_json(
    url: str,
    *,
    token: str | None = None,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    raw: bytes | None = None,
    include_headers: bool = False,
) -> Any:
    """请求 JSON；默认返回 ``(状态码, 响应体)``，``include_headers`` 时附带响应头。"""
    data = raw if raw is not None else (json.dumps(payload).encode("utf-8") if payload is not None else None)
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    status, response_headers, content = request_raw(url, method=method, data=data, headers=headers)
    body = json.loads(content)
    if include_headers:
        return status, body, dict(response_headers)
    return status, body


def request_text(
    url: str,
    *,
    token: str | None = None,
    method: str = "GET",
) -> tuple[int, str, dict[str, str]]:
    """请求任意页面，返回 ``(状态码, 文本, 响应头)``；HTML 页面也走这里。"""
    headers = {}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    status, response_headers, content = request_raw(url, method=method, headers=headers)
    return status, content.decode("utf-8"), dict(response_headers)


def wait_for_approval(
    url: str,
    *,
    token: str | None = None,
    timeout: float = 10.0,
    interval: float = 0.05,
) -> dict[str, Any]:
    """轮询 ``/approvals``，返回第一条待人工审批的任务。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, page = request_json(f"{url}/approvals", token=token)
        assert status == 200, page
        if page["total"]:
            return page["approvals"][0]
        time.sleep(interval)
    raise AssertionError("等待审批任务超时")


def serve_org(
    *,
    cwd: Path,
    spec_path: Path,
    script_path: Path | None = None,
    record_dir: Path | None = None,
    token: str | None = None,
) -> Iterator[str]:
    """启动 ``platoon serve``，产出监听地址；退出时按平台优雅关停。"""
    argv = [
        sys.executable,
        "-m",
        "platoon",
        "serve",
        str(spec_path),
        *(["--script", str(script_path)] if script_path is not None else []),
        *(["--record-dir", str(record_dir)] if record_dir is not None else []),
        "--port",
        "0",
        *(["--token", token] if token is not None else []),
        "--json",
    ]
    proc = subprocess.Popen(
        argv,
        cwd=cwd,
        env=process_env(),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        assert proc.stdout is not None
        line = readline(proc.stdout, timeout=20)
        if not line:
            detail = stderr_when_stopped(proc)
            raise AssertionError(f"HTTP 服务启动失败：{detail}")
        info = json.loads(line)
        assert info["event"] == "listening"
        yield str(info["url"])
    finally:
        try:
            if proc.poll() is None:
                # Windows 的 Popen.send_signal(SIGINT) 不能可靠地走 Ctrl+C 路径；
                # 清理阶段用 terminate 即可，服务语义由 POSIX CI 覆盖。
                if os.name == "nt":
                    proc.terminate()
                else:
                    proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=10)
        finally:
            # 显式关闭管道，避免解释器退出时触发 ResourceWarning。
            for stream in (proc.stdout, proc.stderr):
                with contextlib.suppress(Exception):
                    if stream is not None:
                        stream.close()
