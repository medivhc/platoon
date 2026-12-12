"""三条真实用户旅程：安装 → 启动 → 回合 → 取消、HTTP 渠道、预算明细。

这些用例像用户一样执行仓库根目录的 ``install.sh``，再用安装后的 ``platoon`` 启动组织、
通过 HTTP 触发任务或查询用量明细。它们不 import ``platoon`` 的内部模块，也不使用
``tests/e2e/harness``。任何一条旅程失败都会让测试套件失败。
"""

from __future__ import annotations

import contextlib
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

REPO = Path(__file__).resolve().parents[2]
INSTALL = REPO / "install.sh"
TOKEN = "p17-secret"

pytestmark = pytest.mark.skipif(
    os.name == "nt",
    reason="三条旅程都通过 POSIX install.sh 安装；Windows 由 tests/acceptance/test_windows_scripts.py 覆盖",
)
DEFAULT_TIMEOUT = 20.0
TERMINAL_STATES = {"succeeded", "failed", "cancelled"}

CANCEL_ORG = """\
org: journey-cancel
roles:
  dev:
    reports_to: null
    budget: 1000
    model: scripted
"""

CANCEL_TURNS = """\
dev:
  - {action: report, progress: "开始处理"}
  - {action: wait}
"""

HTTP_ORG = """\
org: journey-http
roles:
  pm:
    reports_to: null
    budget: 1000
    model: scripted
"""

HTTP_TURNS = """\
pm:
  - {action: deliver, status: success, artifact: http-1}
"""

BUDGET_ORG = """\
org: journey-budget
roles:
  pm:
    reports_to: null
    budget: 100
    model: scripted
"""

BUDGET_TURNS = """\
pm:
  - {action: spend, amount: 40}
  - {action: deliver, status: success, artifact: usage-1}
"""


@dataclass(frozen=True)
class Installed:
    """一次真实 ``install.sh`` 的结果。"""

    venv: Path
    platoon: Path
    python: Path
    summary: dict[str, Any]
    stdout: str
    stderr: str


def _clean_env() -> dict[str, str]:
    """去掉测试进程的 PYTHONPATH，确保用的是 venv 里安装好的包。"""
    env = os.environ.copy()
    for name in ("PYTHONPATH", "PYTHONHOME"):
        env.pop(name, None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    return env


def _output(result: subprocess.CompletedProcess[str]) -> str:
    parts = []
    if result.stdout.strip():
        parts.append(f"stdout:\n{result.stdout.strip()}")
    if result.stderr.strip():
        parts.append(f"stderr:\n{result.stderr.strip()}")
    return "\n".join(parts) or "无输出"


def _run(
    args: list[str],
    *,
    cwd: Path = REPO,
    timeout: float = 300,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd,
        env=_clean_env(),
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _venv_bin(venv: Path, name: str) -> Path:
    directory = "Scripts" if os.name == "nt" else "bin"
    suffix = ".exe" if os.name == "nt" else ""
    return venv / directory / f"{name}{suffix}"


@pytest.fixture(scope="module")
def installed(tmp_path_factory: pytest.TempPathFactory) -> Installed:
    """在临时 venv 里跑一次 README 的 ``./install.sh``，后续旅程共用。"""
    root = tmp_path_factory.mktemp("p17-install")
    venv = root / "venv"
    result = _run(
        [
            str(INSTALL),
            "--venv",
            str(venv),
            "--python",
            sys.executable,
            "--json",
        ]
    )
    assert result.returncode == 0, f"install.sh 失败：\n{_output(result)}"
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    assert lines, f"install.sh 没有输出 JSON：\n{_output(result)}"
    summary = json.loads(lines[-1])
    assert summary["ok"] is True, f"install.sh smoke 未通过：\n{_output(result)}"

    platoon = _venv_bin(venv, "platoon")
    python = _venv_bin(venv, "python")
    assert platoon.is_file(), f"安装后缺少控制台入口：{platoon}"
    assert python.is_file(), f"安装后缺少 Python：{python}"
    return Installed(
        venv=venv,
        platoon=platoon,
        python=python,
        summary=summary,
        stdout=result.stdout,
        stderr=result.stderr,
    )


class _LineReader:
    """在后台线程里按行读取子进程输出，避免管道缓冲导致 select/readline 竞争。"""

    def __init__(self, stream: TextIO) -> None:
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._thread = threading.Thread(target=self._pump, args=(stream,), daemon=True)
        self._thread.start()

    def _pump(self, stream: TextIO) -> None:
        for line in stream:
            self._queue.put(line)
        self._queue.put(None)

    def readline(self, timeout: float = DEFAULT_TIMEOUT) -> str:
        try:
            line = self._queue.get(timeout=timeout)
        except queue.Empty:
            raise AssertionError(f"等待子进程输出超时（{timeout}s）") from None
        if line is None:
            raise AssertionError("子进程在输出前退出")
        return line

    def close(self) -> None:
        self._thread.join(timeout=5)


class _Repl:
    """``platoon run`` 的交互式会话；每条命令读取一个 JSON 对象。"""

    def __init__(self, proc: subprocess.Popen[str]) -> None:
        assert proc.stdin is not None
        assert proc.stdout is not None
        self.proc = proc
        self._reader = _LineReader(proc.stdout)
        self._buffer = ""
        self.stderr_text = ""

    def send(self, line: str) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()

    def command(self, line: str) -> Any:
        self.send(line)
        return self._read_json()

    def _read_json(self) -> Any:
        deadline = time.monotonic() + DEFAULT_TIMEOUT
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AssertionError(f"等待命令输出超时（{DEFAULT_TIMEOUT}s）")
            self._buffer += self._reader.readline(timeout=remaining)
            try:
                value = json.loads(self._buffer)
            except json.JSONDecodeError:
                continue
            self._buffer = ""
            return value

    def close(self) -> None:
        if self.proc.poll() is None:
            with contextlib.suppress(BrokenPipeError, ValueError):
                self.send("quit")
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
        self._reader.close()
        if self.proc.stderr is not None:
            self.stderr_text = self.proc.stderr.read()
            self.proc.stderr.close()
        for stream in (self.proc.stdin, self.proc.stdout):
            if stream is not None:
                stream.close()


@contextmanager
def _repl(installed: Installed, args: list[str], *, cwd: Path) -> Iterator[_Repl]:
    proc = subprocess.Popen(
        [str(installed.platoon), *args],
        cwd=cwd,
        env=_clean_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    session = _Repl(proc)
    try:
        yield session
    finally:
        session.close()


def _wait_task(
    repl: _Repl,
    task_id: str,
    predicate: Callable[[dict[str, Any]], bool],
    *,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        last = repl.command(f"task {task_id}")
        if predicate(last):
            return last
        time.sleep(0.02)
    raise AssertionError(f"等待任务 {task_id} 超时（{timeout}s），最后状态：{last!r}")


@contextmanager
def _serve(installed: Installed, args: list[str], *, cwd: Path) -> Iterator[str]:
    proc = subprocess.Popen(
        [str(installed.platoon), "serve", *args],
        cwd=cwd,
        env=_clean_env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout is not None
    reader = _LineReader(proc.stdout)
    try:
        info = json.loads(reader.readline())
        assert info["event"] == "listening", info
        yield info["url"]
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGINT)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        reader.close()
        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                stream.close()


def _request(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    token: str | None = TOKEN,
) -> tuple[int, dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, data=data, method=method, headers=headers)
    try:
        with urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read())
    except HTTPError as exc:
        return exc.code, json.loads(exc.read())


def _wait_http_task(
    url: str,
    task_id: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        status, last = _request(f"{url}/tasks/{task_id}")
        assert status == 200, last
        if last["state"] in TERMINAL_STATES:
            return last
        time.sleep(0.02)
    raise AssertionError(f"HTTP 任务 {task_id} 超时（{timeout}s），最后状态：{last!r}")


def test_user_installs_then_launches_turns_and_cancels(installed: Installed, tmp_path: Path) -> None:
    """安装 → 启动 → 执行一个 scripted 回合 → 取消 → 导出 → 回放。"""
    phases = [phase["name"] for phase in installed.summary["phases"]]
    assert phases == ["init", "turn", "task", "replay"]
    assert all(phase["ok"] for phase in installed.summary["phases"])
    assert installed.summary["task"]["state"] == "succeeded"
    assert installed.summary["replay"]["verified"] is True

    version = _run([str(installed.platoon), "--version"])
    assert version.returncode == 0, _output(version)
    assert version.stdout.strip() == f"platoon {installed.summary['version']}"

    org = _write(tmp_path / "org.yaml", CANCEL_ORG)
    turns = _write(tmp_path / "turns.yaml", CANCEL_TURNS)
    recording = tmp_path / "cancelled.json"

    with _repl(
        installed,
        [
            "run",
            str(org),
            "--script",
            str(turns),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--json",
        ],
        cwd=tmp_path,
    ) as session:
        created = session.command("submit --to dev --acceptance 能运行 实现登录")
        task_id = created["task"]
        assert task_id == "t1"

        running = _wait_task(
            session,
            task_id,
            lambda task: task["state"] == "running" and bool(task["progress"]),
        )
        assert running["progress"] == ["开始处理"]

        cancelled = session.command(f"cancel {task_id}")
        assert cancelled == {"cancelled": task_id}
        final = _wait_task(session, task_id, lambda task: task["state"] == "cancelled")
        assert final["progress"] == ["开始处理"]
        session.send(f"export {recording}")
        session.send("quit")

    assert recording.is_file(), "取消后没有导出录制"
    data = json.loads(recording.read_text(encoding="utf-8"))
    assert data["tasks"]["t1"]["state"] == "cancelled"
    assert any(
        call["role"] == "dev" and call["turn"].get("action") == "report" for call in data["model_calls"]
    )

    replay = _run([str(installed.platoon), "replay", str(recording), "--json"], cwd=tmp_path)
    assert replay.returncode == 0, _output(replay)
    summary = json.loads(replay.stdout)
    assert summary["verified"] is True
    assert summary["tasks"]["t1"]["state"] == "cancelled"


def test_http_channel_journey(installed: Installed, tmp_path: Path) -> None:
    """外部系统通过 HTTP 渠道提交任务、轮询结果并查询用量。"""
    org = _write(tmp_path / "org.yaml", HTTP_ORG)
    turns = _write(tmp_path / "turns.yaml", HTTP_TURNS)

    with _serve(
        installed,
        [
            str(org),
            "--script",
            str(turns),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--port",
            "0",
            "--token",
            TOKEN,
            "--json",
        ],
        cwd=tmp_path,
    ) as url:
        status, health = _request(f"{url}/health", token=None)
        assert status == 200
        assert health["ok"] is True
        assert health["org"] == "journey-http"

        status, created = _request(
            f"{url}/tasks",
            method="POST",
            payload={"goal": "通过 HTTP 交付", "acceptance": "返回任务", "to": "pm"},
        )
        assert status == 202, created
        task_id = created["task"]

        task = _wait_http_task(url, task_id)
        assert task["state"] == "succeeded"
        assert task["result"] == {"artifact": "http-1"}

        status, usage = _request(f"{url}/usage?agent=pm")
        assert status == 200
        assert usage["agent"] == "pm"
        assert usage["limit"] == 1000
        assert usage["model_calls"] >= 1
        assert usage["remaining"] == 1000


def test_budget_detail_journey(installed: Installed, tmp_path: Path) -> None:
    """用户跑完一个花钱的任务后，能从 CLI 看到完整预算与用量明细。"""
    org = _write(tmp_path / "org.yaml", BUDGET_ORG)
    turns = _write(tmp_path / "turns.yaml", BUDGET_TURNS)

    with _repl(
        installed,
        [
            "run",
            str(org),
            "--script",
            str(turns),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--json",
        ],
        cwd=tmp_path,
    ) as session:
        created = session.command("submit --to pm --acceptance 产出交付物 交付用量示例")
        task_id = created["task"]
        task = _wait_task(session, task_id, lambda item: item["state"] == "succeeded")
        assert task["result"] == {"artifact": "usage-1"}

        detail = session.command("usage pm")
        assert detail["used"] == 40
        assert detail["limit"] == 100
        assert detail["remaining"] == 60
        assert detail["spend"] == 40
        assert detail["model_calls"] == 2
        assert detail["model_cost"] == 0
        assert detail["utilization"] == pytest.approx(0.4)

        total = session.command("usage")
        assert total["used"] == 40
        assert total["limit"] >= 100
        assert total["model_calls"] >= 2

        assert session.command("budget pm") == {"used": 40, "limit": 100}
        session.send("quit")
