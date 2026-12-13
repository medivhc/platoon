"""顶层远程审批命令：approvals / takeover（F-CLI-011）。

用真实 ``platoon serve`` 子进程和真实 CLI 子进程验证：命令行只通过 HTTP 渠道
观察和接管审批任务，不 import 组织内部接口。
"""

from __future__ import annotations

import json
import os
import queue
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"
TOKEN = "p67-secret"

SPEC = """\
org: remote-approval-demo
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
  dev:
    reports_to: pm
    budget: 10000
    model: scripted
supervision:
  max_rejections: 1
"""

SCRIPT = """\
pm:
  - {action: delegate, to: dev, goal: 实现登录接口, acceptance: 单测通过}
  - {action: wait}
  - {action: reject, reason: 缺少错误处理}
  - {action: wait}
  - {action: reject, reason: 还是不行}
  - {action: wait}
  - {action: accept}
  - {action: deliver, status: success, artifact: root.py}
dev:
  - {action: deliver, status: success, artifact: login_v1.py}
  - {action: deliver, status: success, artifact: login_v2.py}
  - {action: deliver, status: success, artifact: login_v3.py}
"""

pytestmark = pytest.mark.mvp


def _run(
    args: list[str], *, cwd: Path, env_extra: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )


def _request(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
) -> tuple[int, Any]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        url,
        data=data,
        method=method,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read())
    except HTTPError as exc:
        return exc.code, json.loads(exc.read())


def _readline(stream: Any, *, timeout: float) -> str:
    lines: queue.Queue[str] = queue.Queue(maxsize=1)
    threading.Thread(target=lambda: lines.put(stream.readline()), daemon=True).start()
    try:
        return lines.get(timeout=timeout)
    except queue.Empty:
        return ""


def _serve(tmp_path: Path):
    spec = tmp_path / "org.yaml"
    script = tmp_path / "script.yaml"
    spec.write_text(SPEC, encoding="utf-8")
    script.write_text(SCRIPT, encoding="utf-8")

    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "platoon",
            "serve",
            str(spec),
            "--script",
            str(script),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--port",
            "0",
            "--token",
            TOKEN,
            "--json",
        ],
        cwd=tmp_path,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        assert proc.stdout is not None
        line = _readline(proc.stdout, timeout=20)
        if not line:
            detail = _stderr_when_stopped(proc)
            raise AssertionError(f"HTTP 服务启动失败：{detail}")
        info = json.loads(line)
        assert info["event"] == "listening"
        yield info["url"]
    finally:
        try:
            if proc.poll() is None:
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
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()


def _stderr_when_stopped(proc: subprocess.Popen[str]) -> str:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    assert proc.stderr is not None
    return proc.stderr.read()


@pytest.fixture
def approval_server(tmp_path: Path):
    yield from _serve(tmp_path)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _submit_and_wait_for_approval(url: str) -> str:
    status, created = _request(
        f"{url}/tasks",
        method="POST",
        payload={"goal": "交付登录功能", "acceptance": "可以登录", "to": "pm"},
    )
    assert status == 202
    assert created["task"] == "t1"

    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        status, page = _request(f"{url}/approvals")
        assert status == 200
        if page["total"]:
            assert page["approvals"][0]["id"] == "t2"
            return str(page["approvals"][0]["id"])
        time.sleep(0.05)
    raise AssertionError("等待审批任务超时")


def _wait_for_root_success(url: str) -> dict[str, Any]:
    deadline = time.monotonic() + 10.0
    root: dict[str, Any] = {}
    while time.monotonic() < deadline:
        status, root = _request(f"{url}/tasks/t1")
        assert status == 200
        if root["state"] in {"succeeded", "failed", "cancelled"}:
            return root
        time.sleep(0.05)
    raise AssertionError(f"根任务未在限定时间内结束：{root}")


@pytest.mark.feature("F-CLI-011")
def test_F_CLI_011_approvals_lists_waiting_tasks(approval_server: str, tmp_path: Path):
    _submit_and_wait_for_approval(approval_server)

    result = _run(
        ["approvals", "--url", approval_server, "--token", TOKEN, "--json"],
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    page = json.loads(result.stdout)
    assert page["org"] == "remote-approval-demo"
    assert page["total"] == 1
    assert page["approvals"][0]["id"] == "t2"
    assert "连续打回" in page["approvals"][0]["reason"]

    human = _run(
        ["approvals", "--url", approval_server, "--token", TOKEN],
        cwd=tmp_path,
    )
    assert human.returncode == 0, human.stderr
    assert "t2" in human.stdout
    assert "连续打回" in human.stdout
    assert "platoon takeover <id>" in human.stdout


@pytest.mark.feature("F-CLI-011")
def test_F_CLI_011_approvals_says_when_nothing_is_waiting(approval_server: str, tmp_path: Path):
    result = _run(
        ["approvals", "--url", approval_server, "--token", TOKEN],
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stderr
    assert "没有等待人工审批的任务" in result.stdout


@pytest.mark.feature("F-CLI-011")
def test_F_CLI_011_takeover_continue_resumes_the_task(approval_server: str, tmp_path: Path):
    _submit_and_wait_for_approval(approval_server)

    result = _run(
        [
            "takeover",
            "t2",
            "continue",
            "补上错误处理",
            "--url",
            approval_server,
            "--token",
            TOKEN,
            "--json",
        ],
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stderr
    task = json.loads(result.stdout)
    assert task["id"] == "t2"
    assert task["state"] in {"running", "delivered", "succeeded"}
    assert task["state"] != "awaiting_human"

    root = _wait_for_root_success(approval_server)
    assert root["state"] == "succeeded"
    assert root["result"] == {"artifact": "root.py"}

    status, page = _request(f"{approval_server}/approvals")
    assert status == 200
    assert page["total"] == 0


@pytest.mark.feature("F-CLI-011")
def test_F_CLI_011_takeover_deliver_records_the_human_result(approval_server: str, tmp_path: Path):
    _submit_and_wait_for_approval(approval_server)

    result = _run(
        [
            "takeover",
            "t2",
            "deliver",
            '{"artifact": "human.py"}',
            "--url",
            approval_server,
            "--token",
            TOKEN,
            "--json",
        ],
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stderr
    task = json.loads(result.stdout)
    assert task["id"] == "t2"
    assert task["state"] == "succeeded"
    assert task["result"] == {"artifact": "human.py"}

    root = _wait_for_root_success(approval_server)
    assert root["state"] == "succeeded"


@pytest.mark.feature("F-CLI-011")
def test_F_CLI_011_takeover_deliver_wraps_scalar_payload(approval_server: str, tmp_path: Path):
    _submit_and_wait_for_approval(approval_server)

    result = _run(
        [
            "takeover",
            "t2",
            "deliver",
            "42",
            "--url",
            approval_server,
            "--token",
            TOKEN,
            "--json",
        ],
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stderr
    task = json.loads(result.stdout)
    assert task["state"] == "succeeded"
    assert task["result"] == {"value": 42}


@pytest.mark.feature("F-CLI-011")
def test_F_CLI_011_takeover_cancel_closes_the_approval(approval_server: str, tmp_path: Path):
    _submit_and_wait_for_approval(approval_server)

    result = _run(
        ["takeover", "t2", "cancel", "--url", approval_server, "--token", TOKEN, "--json"],
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stderr
    task = json.loads(result.stdout)
    assert task["id"] == "t2"
    assert task["state"] == "cancelled"

    status, page = _request(f"{approval_server}/approvals")
    assert status == 200
    assert page["total"] == 0


@pytest.mark.feature("F-CLI-011")
def test_F_CLI_011_takeover_requires_continue_and_deliver_payloads(approval_server: str, tmp_path: Path):
    for decision in ("continue", "deliver"):
        result = _run(
            [
                "takeover",
                "t2",
                decision,
                "--url",
                "http://127.0.0.1:1",
                "--token",
                TOKEN,
            ],
            cwd=tmp_path,
        )
        assert result.returncode == 2, (decision, result.stderr)
        assert "cli_error" in result.stderr
        assert "payload" in result.stderr
        assert "无法连接" not in result.stderr


@pytest.mark.feature("F-CLI-011")
def test_F_CLI_011_takeover_reports_server_contract_errors(approval_server: str, tmp_path: Path):
    _submit_and_wait_for_approval(approval_server)

    unknown = _run(
        ["takeover", "t404", "cancel", "--url", approval_server, "--token", TOKEN],
        cwd=tmp_path,
    )
    assert unknown.returncode == 2
    assert "unknown_task" in unknown.stderr
    assert "t404" in unknown.stderr

    not_waiting = _run(
        ["takeover", "t1", "cancel", "--url", approval_server, "--token", TOKEN],
        cwd=tmp_path,
    )
    assert not_waiting.returncode == 2
    assert "invalid_state" in not_waiting.stderr
    assert "awaiting_human" in not_waiting.stderr

    unauthorized = _run(
        ["takeover", "t2", "cancel", "--url", approval_server, "--token", "wrong"],
        cwd=tmp_path,
    )
    assert unauthorized.returncode == 2
    assert "unauthorized" in unauthorized.stderr
    assert "提示：" in unauthorized.stderr


@pytest.mark.feature("F-CLI-011")
def test_F_CLI_011_takeover_on_terminal_task_reports_already_ended(approval_server: str, tmp_path: Path):
    _submit_and_wait_for_approval(approval_server)

    delivered = _run(
        [
            "takeover",
            "t2",
            "deliver",
            '{"artifact": "human.py"}',
            "--url",
            approval_server,
            "--token",
            TOKEN,
        ],
        cwd=tmp_path,
    )
    assert delivered.returncode == 0, delivered.stderr

    repeated = _run(
        ["takeover", "t2", "cancel", "--url", approval_server, "--token", TOKEN],
        cwd=tmp_path,
    )
    assert repeated.returncode == 2
    assert "task_already_ended" in repeated.stderr
    assert "已结束" in repeated.stderr


@pytest.mark.feature("F-CLI-011")
def test_F_CLI_011_takeover_reports_an_unreachable_server(tmp_path: Path):
    port = _free_port()
    result = _run(
        ["takeover", "t2", "cancel", "--url", f"http://127.0.0.1:{port}", "--token", TOKEN],
        cwd=tmp_path,
    )

    assert result.returncode == 1
    assert "cli_error" in result.stderr
    assert str(port) in result.stderr
    assert "提示：" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.feature("F-CLI-011")
def test_F_CLI_011_remote_defaults_come_from_environment(approval_server: str, tmp_path: Path):
    _submit_and_wait_for_approval(approval_server)
    env = {"PLATOON_API_URL": approval_server, "PLATOON_API_TOKEN": TOKEN}

    listed = _run(["approvals", "--json"], cwd=tmp_path, env_extra=env)
    assert listed.returncode == 0, listed.stderr
    assert json.loads(listed.stdout)["approvals"][0]["id"] == "t2"

    taken = _run(
        ["takeover", "t2", "continue", "补上错误处理", "--json"],
        cwd=tmp_path,
        env_extra=env,
    )
    assert taken.returncode == 0, taken.stderr
    assert json.loads(taken.stdout)["id"] == "t2"
    assert json.loads(taken.stdout)["state"] != "awaiting_human"


@pytest.mark.feature("F-CLI-011")
def test_F_CLI_011_remote_arguments_are_validated(tmp_path: Path):
    bad_url = _run(
        ["approvals", "--url", "ftp://127.0.0.1:8080", "--token", TOKEN],
        cwd=tmp_path,
    )
    assert bad_url.returncode == 2
    assert "参数错误" in bad_url.stderr
    assert "http" in bad_url.stderr

    bad_timeout = _run(
        ["approvals", "--url", "http://127.0.0.1:8080", "--timeout", "0"],
        cwd=tmp_path,
    )
    assert bad_timeout.returncode == 2
    assert "参数错误" in bad_timeout.stderr

    bad_decision = _run(
        ["takeover", "t2", "explode", "--url", "http://127.0.0.1:8080"],
        cwd=tmp_path,
    )
    assert bad_decision.returncode == 2
    assert "参数错误" in bad_decision.stderr
