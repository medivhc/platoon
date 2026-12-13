"""真实用户旅程：安装 → 启动 → 回合 → 取消、HTTP 渠道、预算明细与 P3 CLI 闭环。

这些用例像用户一样执行仓库根目录的 ``install.sh``，再用安装后的 ``platoon`` 启动组织、
运行/导出/回放录制、通过 HTTP 触发任务或查询用量明细。它们不 import ``platoon`` 的内部
模块，也不使用 ``tests/e2e/harness``。任何一条旅程失败都会让测试套件失败。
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

MONITOR_APPROVAL_ORG = """\
org: journey-monitor-approval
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
  heartbeat_timeout_s: 5.0
  max_rejections: 1
  max_violations: 2
  max_invalid_outputs: 2
"""

MONITOR_APPROVAL_TURNS = """\
pm:
  - {action: delegate, to: dev, goal: 实现监控页, acceptance: 指标可见}
  - {action: wait}
  - {action: reject, reason: 缺少监控指标}
  - {action: wait}
  - {action: reject, reason: 仍缺少监控指标}
  - {action: wait}
dev:
  - {action: deliver, status: success, artifact: monitor-v1}
  - {action: deliver, status: success, artifact: monitor-v2}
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

P3_ORG = """\
org: journey-p3
roles:
  pm:
    reports_to: null
    budget: 1000
    model: scripted
"""

P3_TURNS = """\
pm:
  - {action: deliver, status: success, artifact: p3-loop-1}
"""

TAKEOVER_ORG = """\
org: journey-takeover
roles:
  pm:
    reports_to: null
    budget: 1000
    model: scripted
  dev:
    reports_to: pm
    budget: 1000
    model: scripted
"""

TAKEOVER_TURNS = """\
pm:
  - {action: delegate, to: dev, goal: 写代码, acceptance: 能跑}
  - {action: wait}
  - {action: reject, reason: 第一次打回}
  - {action: wait}
  - {action: reject, reason: 第二次打回}
  - {action: wait}
  - {action: reject, reason: 第三次打回}
  - {action: wait}
  - {action: accept}
  - {action: deliver, status: success, artifact: release-2}
dev:
  - {action: deliver, status: success, artifact: login-v1}
  - {action: deliver, status: success, artifact: login-v2}
  - {action: deliver, status: success, artifact: login-v3}
  - {action: deliver, status: success, artifact: login-v4}
"""

WAIT_TURNS = """\
pm:
  - {action: wait}
"""

CANCELLED_APPROVAL_TURNS = """\
pm:
  - {action: delegate, to: dev, goal: 写代码, acceptance: 能跑}
  - {action: wait}
  - {action: reject, reason: 第一次打回}
  - {action: wait}
  - {action: reject, reason: 第二次打回}
  - {action: wait}
  - {action: reject, reason: 第三次打回}
  - {action: wait}
  - {action: accept}
  - {action: deliver, status: failure, reason: 子任务被人工取消}
dev:
  - {action: deliver, status: success, artifact: login-v1}
  - {action: deliver, status: success, artifact: login-v2}
  - {action: deliver, status: success, artifact: login-v3}
"""

MEMBERSHIP_ORG = """\
org: journey-members
roles:
  pm:
    reports_to: null
    budget: 1000
    model: scripted
members:
  alice:
    role: owner
    display_name: Alice
  bob:
    role: admin
  carol:
    role: member
"""

MEMBERSHIP_TURNS = """\
pm:
  - {action: deliver, status: success, artifact: member-task-1}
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


def _wait_file(path: Path, *, timeout: float = DEFAULT_TIMEOUT) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file():
            return
        time.sleep(0.02)
    raise AssertionError(f"等待文件 {path} 超时（{timeout}s）")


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


def _request_text(
    url: str,
    *,
    token: str | None = TOKEN,
) -> tuple[int, str, dict[str, str]]:
    headers = {}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=10) as response:
            return response.status, response.read().decode("utf-8"), dict(response.headers)
    except HTTPError as exc:
        return exc.code, exc.read().decode("utf-8"), dict(exc.headers)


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


def _wait_http_approval(url: str, *, timeout: float = DEFAULT_TIMEOUT) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, page = _request(f"{url}/approvals")
        assert status == 200, page
        if page["total"]:
            return page["approvals"][0]
        time.sleep(0.02)
    raise AssertionError(f"等待 HTTP 审批超时（{timeout}s）")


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


def _p3_recording(installed: Installed, root: Path) -> Path:
    """用安装后的 CLI 跑一次 run → export，返回录制路径。"""
    org = _write(root / "p3-org.yaml", P3_ORG)
    turns = _write(root / "p3-turns.yaml", P3_TURNS)
    recording = root / "p3-run.json"
    result = _run(
        [
            str(installed.platoon),
            "run",
            str(org),
            "--script",
            str(turns),
            "--record-dir",
            str(root / "p3-recordings"),
            "--submit",
            "验证 P3 产品闭环",
            "--acceptance",
            "可以确定性回放",
            "--to",
            "pm",
            "--wait",
            "5",
            "--export",
            str(recording),
            "--json",
        ],
        cwd=root,
    )
    assert result.returncode == 0, _output(result)
    assert recording.is_file(), "run 成功后没有导出录制"
    return recording


def test_cli_run_export_replay_journey(installed: Installed, tmp_path: Path) -> None:
    """已安装 CLI：run → export → replay，无需模型即可校验同一结果。"""
    recording = _p3_recording(installed, tmp_path)
    recorded = json.loads(recording.read_text(encoding="utf-8"))
    assert recorded["org"]["org"] == "journey-p3"
    assert recorded["tasks"]["t1"]["state"] == "succeeded"
    assert recorded["tasks"]["t1"]["result"] == {"artifact": "p3-loop-1"}
    assert recorded["model_calls"], "运行阶段应当录到模型调用"

    replay = _run(
        [str(installed.platoon), "replay", str(recording), "--json"],
        cwd=tmp_path,
    )
    assert replay.returncode == 0, _output(replay)
    summary = json.loads(replay.stdout)
    assert summary["verified"] is True
    assert summary["org"] == "journey-p3"
    assert summary["tasks"]["t1"]["state"] == "succeeded"
    assert summary["model_calls"] == len(recorded["model_calls"])

    selected = _run(
        [str(installed.platoon), "replay", str(recording), "--task", "t1", "--json"],
        cwd=tmp_path,
    )
    assert selected.returncode == 0, _output(selected)
    assert set(json.loads(selected.stdout)["tasks"]) == {"t1"}


def test_cli_replay_reports_diverged_and_invalid_then_recovers(installed: Installed, tmp_path: Path) -> None:
    """回放错误路径：分叉、损坏 JSON、修复同一文件后恢复。"""
    recording = _p3_recording(installed, tmp_path)
    original = recording.read_text(encoding="utf-8")
    data = json.loads(original)

    diverged_data = json.loads(original)
    diverged_data["task_events"].pop()
    diverged = tmp_path / "p3-diverged.json"
    diverged.write_text(json.dumps(diverged_data, ensure_ascii=False), encoding="utf-8")
    diverged_result = _run(
        [str(installed.platoon), "replay", str(diverged)],
        cwd=tmp_path,
    )
    assert diverged_result.returncode == 2, _output(diverged_result)
    assert "replay_diverged" in diverged_result.stderr
    assert "task_events" in diverged_result.stderr
    assert "Traceback" not in diverged_result.stderr

    recording.write_text("{broken", encoding="utf-8")
    invalid_result = _run(
        [str(installed.platoon), "replay", str(recording)],
        cwd=tmp_path,
    )
    assert invalid_result.returncode == 2, _output(invalid_result)
    assert "invalid_recording" in invalid_result.stderr
    assert "Traceback" not in invalid_result.stderr

    recording.write_text(original, encoding="utf-8")
    repaired = _run(
        [str(installed.platoon), "replay", str(recording), "--json"],
        cwd=tmp_path,
    )
    assert repaired.returncode == 0, _output(repaired)
    assert json.loads(repaired.stdout)["verified"] is True
    assert data["tasks"]["t1"]["state"] == "succeeded"


def test_cli_interrupt_exports_recording_and_exits_130(installed: Installed, tmp_path: Path) -> None:
    """真实 Ctrl-C：先导出录制、停止组织，再以稳定退出码 130 结束。"""
    org = _write(tmp_path / "p3-interrupt-org.yaml", P3_ORG)
    recording = tmp_path / "p3-interrupted.json"

    with _repl(
        installed,
        [
            "run",
            str(org),
            "--record-dir",
            str(tmp_path / "p3-interrupt-recordings"),
            "--export",
            str(recording),
            "--json",
        ],
        cwd=tmp_path,
    ) as session:
        session.command("agents")
        session.proc.send_signal(signal.SIGINT)
        code = session.proc.wait(timeout=10)

    assert code == 130
    assert recording.is_file(), "Ctrl-C 后没有导出请求的录制"
    data = json.loads(recording.read_text(encoding="utf-8"))
    assert data["org"]["org"] == "journey-p3"


def test_cli_submit_without_to_fails_before_launch(installed: Installed, tmp_path: Path) -> None:
    """启动前参数校验：--submit 缺少 --to 时退出 2，且不创建录制目录。"""
    org = _write(tmp_path / "p3-invalid-org.yaml", P3_ORG)
    record_dir = tmp_path / "p3-invalid-recordings"
    result = _run(
        [
            str(installed.platoon),
            "run",
            str(org),
            "--record-dir",
            str(record_dir),
            "--submit",
            "缺少目标角色",
        ],
        cwd=tmp_path,
    )
    assert result.returncode == 2, _output(result)
    assert "--to" in result.stderr
    assert not record_dir.exists()


def test_cli_replay_publish_and_stop_journey(installed: Installed, tmp_path: Path) -> None:
    """已安装 CLI：发布与停止都在录制位置注入，回放后任务状态一致。"""
    org = _write(tmp_path / "p3-actions-org.yaml", P3_ORG)
    turns = _write(tmp_path / "p3-actions-turns.yaml", WAIT_TURNS)
    recording = tmp_path / "p3-actions-run.json"

    with _repl(
        installed,
        [
            "run",
            str(org),
            "--script",
            str(turns),
            "--record-dir",
            str(tmp_path / "p3-actions-recordings"),
            "--export",
            str(recording),
            "--json",
        ],
        cwd=tmp_path,
    ) as session:
        created = session.command("submit --to pm --acceptance 可以回放 发布后停止")
        task_id = created["task"]
        _wait_task(session, task_id, lambda task: task["state"] in {"accepted", "running"})
        published = session.command("publish org/eng/pm/build hello")
        assert published == {"published": "org/eng/pm/build"}
        session.send("stop")
        code = session.proc.wait(timeout=10)

    assert code == 0
    assert recording.is_file(), "发布/停止后没有导出录制"
    data = json.loads(recording.read_text(encoding="utf-8"))
    assert [action["action"] for action in data["human_actions"]] == ["submit", "publish", "stop"]
    assert data["tasks"][task_id]["state"] == "cancelled"

    replay = _run(
        [str(installed.platoon), "replay", str(recording), "--json"],
        cwd=tmp_path,
    )
    assert replay.returncode == 0, _output(replay)
    summary = json.loads(replay.stdout)
    assert summary["verified"] is True
    assert summary["tasks"][task_id]["state"] == "cancelled"


def test_cli_replay_takeover_journey(installed: Installed, tmp_path: Path) -> None:
    """已安装 CLI：人工接管在中段注入，回放后打回次数与最终结果一致。"""
    org = _write(tmp_path / "p3-takeover-org.yaml", TAKEOVER_ORG)
    turns = _write(tmp_path / "p3-takeover-turns.yaml", TAKEOVER_TURNS)
    recording = tmp_path / "p3-takeover-run.json"

    with _repl(
        installed,
        [
            "run",
            str(org),
            "--script",
            str(turns),
            "--record-dir",
            str(tmp_path / "p3-takeover-recordings"),
            "--export",
            str(recording),
            "--json",
        ],
        cwd=tmp_path,
    ) as session:
        created = session.command("submit --to pm --acceptance 可以登录 交付登录功能")
        root_id = created["task"]
        delegated = _wait_task(session, root_id, lambda task: bool(task["children"]))
        child_id = delegated["children"][0]
        _wait_task(session, child_id, lambda task: task["state"] == "awaiting_human")
        session.command(f"takeover {child_id} continue 按打回意见修复")
        _wait_task(session, root_id, lambda task: task["state"] == "succeeded")
        session.send("quit")

    assert recording.is_file(), "人工接管后没有导出录制"
    data = json.loads(recording.read_text(encoding="utf-8"))
    # quit 与 stop 一样先停止组织再导出，因此录制末尾会多一条 stop 人类操作。
    assert [action["action"] for action in data["human_actions"]] == ["submit", "takeover", "stop"]
    assert data["tasks"][child_id]["rejections"] == 3

    replay = _run(
        [str(installed.platoon), "replay", str(recording), "--json"],
        cwd=tmp_path,
    )
    assert replay.returncode == 0, _output(replay)
    summary = json.loads(replay.stdout)
    assert summary["verified"] is True
    assert summary["tasks"][root_id]["state"] == "succeeded"
    assert summary["tasks"][child_id]["state"] == "succeeded"
    assert summary["tasks"][child_id]["rejections"] == 3


def test_cli_replay_pending_approval_journey(installed: Installed, tmp_path: Path) -> None:
    """P68 边界：录制停在待审批，回放也必须停在同一个审批点，而不是替人做决定。"""
    org = _write(tmp_path / "pending-org.yaml", TAKEOVER_ORG)
    turns = _write(tmp_path / "pending-turns.yaml", TAKEOVER_TURNS)
    recording = tmp_path / "pending-run.json"

    with _repl(
        installed,
        [
            "run",
            str(org),
            "--script",
            str(turns),
            "--record-dir",
            str(tmp_path / "pending-recordings"),
            "--json",
        ],
        cwd=tmp_path,
    ) as session:
        created = session.command("submit --to pm --acceptance 可以登录 交付登录功能")
        root_id = created["task"]
        delegated = _wait_task(session, root_id, lambda task: bool(task["children"]))
        child_id = delegated["children"][0]
        _wait_task(session, child_id, lambda task: task["state"] == "awaiting_human")

        # 先导出待审批快照，再退出；quit 的 stop 不会覆盖这份录制。
        session.send(f"export {recording}")
        _wait_file(recording)
        session.send("quit")

    data = json.loads(recording.read_text(encoding="utf-8"))
    assert data["tasks"][child_id]["state"] == "awaiting_human"
    assert [action["action"] for action in data["human_actions"]] == ["submit"]

    replay = _run(
        [str(installed.platoon), "replay", str(recording), "--json"],
        cwd=tmp_path,
    )
    assert replay.returncode == 0, _output(replay)
    summary = json.loads(replay.stdout)
    assert summary["verified"] is True
    assert summary["tasks"][child_id]["state"] == "awaiting_human"
    assert summary["tasks"][child_id]["rejections"] == 3


def test_cli_replay_cancelled_approval_journey(installed: Installed, tmp_path: Path) -> None:
    """P68 边界：人工取消审批中的子任务后，回放也要复现子任务取消与父任务失败。"""
    org = _write(tmp_path / "cancelled-org.yaml", TAKEOVER_ORG)
    turns = _write(tmp_path / "cancelled-turns.yaml", CANCELLED_APPROVAL_TURNS)
    recording = tmp_path / "cancelled-approval.json"

    with _repl(
        installed,
        [
            "run",
            str(org),
            "--script",
            str(turns),
            "--record-dir",
            str(tmp_path / "cancelled-recordings"),
            "--export",
            str(recording),
            "--json",
        ],
        cwd=tmp_path,
    ) as session:
        created = session.command("submit --to pm --acceptance 可以登录 交付登录功能")
        root_id = created["task"]
        delegated = _wait_task(session, root_id, lambda task: bool(task["children"]))
        child_id = delegated["children"][0]
        _wait_task(session, child_id, lambda task: task["state"] == "awaiting_human")

        cancelled = session.command(f"takeover {child_id} cancel")
        assert cancelled["state"] == "cancelled"
        failed = _wait_task(session, root_id, lambda task: task["state"] == "failed")
        assert failed["failure_reason"] == "子任务被人工取消"
        session.send("quit")

    _wait_file(recording)
    data = json.loads(recording.read_text(encoding="utf-8"))
    assert [action["action"] for action in data["human_actions"]] == [
        "submit",
        "takeover",
        "stop",
    ]
    assert data["tasks"][child_id]["state"] == "cancelled"

    replay = _run(
        [str(installed.platoon), "replay", str(recording), "--json"],
        cwd=tmp_path,
    )
    assert replay.returncode == 0, _output(replay)
    summary = json.loads(replay.stdout)
    assert summary["verified"] is True
    assert summary["tasks"][child_id]["state"] == "cancelled"
    assert summary["tasks"][root_id]["state"] == "failed"
    assert summary["tasks"][root_id]["failure_reason"] == "子任务被人工取消"


def test_cli_install_run_and_error_paths_journey(installed: Installed, tmp_path: Path) -> None:
    """安装后的 CLI 在声明、启动、回放与远程审批错误路径上都给稳定错误码，不泄露 traceback。"""
    good = _write(tmp_path / "good-org.yaml", TAKEOVER_ORG)

    valid = _run([str(installed.platoon), "validate", str(good), "--json"], cwd=tmp_path)
    assert valid.returncode == 0, _output(valid)
    assert json.loads(valid.stdout)["org"] == "journey-takeover"

    missing = _run(
        [str(installed.platoon), "validate", str(tmp_path / "missing.yaml")],
        cwd=tmp_path,
    )
    assert missing.returncode == 2, _output(missing)
    assert "invalid_org_spec" in missing.stderr
    assert "Traceback" not in missing.stderr

    bad = _write(tmp_path / "bad-org.yaml", "org: bad\nroles:\n  pm:\n    budget: 10\n")
    invalid = _run([str(installed.platoon), "validate", str(bad)], cwd=tmp_path)
    assert invalid.returncode == 2, _output(invalid)
    assert "invalid_org_spec" in invalid.stderr
    assert "platoon validate" in invalid.stderr
    assert "Traceback" not in invalid.stderr

    broken_turns = _write(tmp_path / "broken-turns.yaml", "pm:\n  - {action: explode}\n")
    broken_run = _run(
        [
            str(installed.platoon),
            "run",
            str(good),
            "--script",
            str(broken_turns),
            "--record-dir",
            str(tmp_path / "broken-recordings"),
        ],
        cwd=tmp_path,
    )
    assert broken_run.returncode == 1, _output(broken_run)
    assert "cli_error" in broken_run.stderr
    assert "Traceback" not in broken_run.stderr

    not_a_dir = _write(tmp_path / "not-a-dir", "x")
    bad_record_dir = _run(
        [str(installed.platoon), "run", str(good), "--record-dir", str(not_a_dir)],
        cwd=tmp_path,
    )
    assert bad_record_dir.returncode == 1, _output(bad_record_dir)
    assert "cli_error" in bad_record_dir.stderr
    assert "Traceback" not in bad_record_dir.stderr

    replay_dir = _run([str(installed.platoon), "replay", str(tmp_path)], cwd=tmp_path)
    assert replay_dir.returncode == 1, _output(replay_dir)
    assert "cli_error" in replay_dir.stderr
    assert "replay" in replay_dir.stderr
    assert "Traceback" not in replay_dir.stderr

    unreachable = _run(
        [str(installed.platoon), "approvals", "--url", "http://127.0.0.1:1", "--timeout", "1"],
        cwd=tmp_path,
    )
    assert unreachable.returncode == 1, _output(unreachable)
    assert "cli_error" in unreachable.stderr
    assert "platoon serve" in unreachable.stderr
    assert "Traceback" not in unreachable.stderr

    missing_payload = _run(
        [str(installed.platoon), "takeover", "t1", "continue", "--url", "http://127.0.0.1:1"],
        cwd=tmp_path,
    )
    assert missing_payload.returncode == 2, _output(missing_payload)
    assert "需要 payload" in missing_payload.stderr
    assert "Traceback" not in missing_payload.stderr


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


@pytest.mark.feature("F-COMM-005")
def test_http_monitoring_dashboard_journey(installed: Installed, tmp_path: Path) -> None:
    """外部系统完成一次任务后，能从指标 API、Prometheus 文本与 HTML 面板看到同一状态。"""
    org = _write(tmp_path / "monitor-org.yaml", HTTP_ORG)
    turns = _write(tmp_path / "monitor-turns.yaml", HTTP_TURNS)

    with _serve(
        installed,
        [
            str(org),
            "--script",
            str(turns),
            "--record-dir",
            str(tmp_path / "monitor-recordings"),
            "--port",
            "0",
            "--token",
            TOKEN,
            "--json",
        ],
        cwd=tmp_path,
    ) as url:
        status, created = _request(
            f"{url}/tasks",
            method="POST",
            payload={"goal": "交付可观测结果", "acceptance": "指标可见", "to": "pm"},
        )
        assert status == 202, created
        task = _wait_http_task(url, created["task"])
        assert task["state"] == "succeeded"
        assert task["result"] == {"artifact": "http-1"}

        status, metrics = _request(f"{url}/metrics")
        assert status == 200, metrics
        assert metrics["ok"] is True
        assert metrics["up"] == 1
        assert metrics["org"] == "journey-http"
        assert metrics["version"] == installed.summary["version"]
        assert metrics["uptime_seconds"] >= 0
        assert metrics["tasks"]["total"] == 1
        assert metrics["tasks"]["by_state"] == {"succeeded": 1}
        assert metrics["tasks"]["terminal"] == {"cancelled": 0, "failed": 0, "succeeded": 1}
        assert metrics["tasks"]["failure_ratio"] == 0.0
        assert metrics["approvals"] == {"pending": 0, "rejections": 0, "task_ids": []}
        assert metrics["agents"]["total"] == 1
        assert metrics["budget"]["limit"] == 1000
        assert metrics["budget"]["model_calls"] >= 1
        assert metrics["supervisor"] == {"state": "normal", "task": None}

        status, text, headers = _request_text(f"{url}/metrics?format=prometheus")
        assert status == 200
        assert headers["Content-Type"].startswith("text/plain")
        assert 'platoon_info{org="journey-http"' in text
        assert 'platoon_tasks_total{state="succeeded"} 1' in text
        assert "platoon_approval_backlog 0" in text
        assert "platoon_agents_total 1" in text

        status, page, headers = _request_text(f"{url}/dashboard")
        assert status == 200
        assert headers["Content-Type"].startswith("text/html")
        for needle in ("发布后监控", "journey-http", "任务状态", "succeeded", "JSON 指标"):
            assert needle in page, needle


@pytest.mark.feature("F-COMM-005")
def test_http_approval_monitoring_journey(installed: Installed, tmp_path: Path) -> None:
    """审批积压会出现在指标和面板中；接管取消后指标归零并记录终态。"""
    org = _write(tmp_path / "monitor-approval-org.yaml", MONITOR_APPROVAL_ORG)
    turns = _write(tmp_path / "monitor-approval-turns.yaml", MONITOR_APPROVAL_TURNS)

    with _serve(
        installed,
        [
            str(org),
            "--script",
            str(turns),
            "--record-dir",
            str(tmp_path / "monitor-approval-recordings"),
            "--port",
            "0",
            "--token",
            TOKEN,
            "--json",
        ],
        cwd=tmp_path,
    ) as url:
        status, created = _request(
            f"{url}/tasks",
            method="POST",
            payload={"goal": "交付带审批的任务", "acceptance": "审批可见", "to": "pm"},
        )
        assert status == 202, created
        approval = _wait_http_approval(url)
        assert approval["id"] == "t2"
        assert approval["state"] == "awaiting_human"
        assert approval["rejections"] == 2

        status, metrics = _request(f"{url}/metrics")
        assert status == 200, metrics
        assert metrics["tasks"]["by_state"]["awaiting_human"] == 1
        assert metrics["approvals"] == {"pending": 1, "rejections": 2, "task_ids": ["t2"]}
        assert metrics["supervisor"] == {"state": "awaiting_human", "task": "t2"}

        status, page, _headers = _request_text(f"{url}/dashboard")
        assert status == 200
        for needle in ("待审批", "t2", "仍缺少监控指标", "awaiting_human"):
            assert needle in page, needle

        status, cancelled = _request(
            f"{url}/approvals/t2/takeover",
            method="POST",
            payload={"decision": "cancel"},
        )
        assert status == 200, cancelled
        assert cancelled["state"] == "cancelled"

        status, metrics = _request(f"{url}/metrics")
        assert status == 200, metrics
        assert metrics["approvals"] == {"pending": 0, "rejections": 0, "task_ids": []}
        assert metrics["tasks"]["by_state"]["cancelled"] == 1
        assert metrics["tasks"]["terminal"]["cancelled"] == 1
        assert metrics["supervisor"] == {"state": "normal", "task": None}

        status, page = _request(f"{url}/approvals")
        assert status == 200
        assert page["total"] == 0

        status, page, _headers = _request_text(f"{url}/dashboard")
        assert status == 200
        assert "当前没有等待人工审批的任务" in page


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


CHANNEL_ORG = """\
org: journey-channels
roles:
  pm:
    reports_to: null
    budget: 1000
    model: scripted
    subscribe: ["org/**"]
  dev:
    reports_to: pm
    budget: 1000
    model: scripted
    subscribe: ["org/eng/dev/**"]
  qa:
    reports_to: pm
    budget: 1000
    model: scripted
    subscribe: ["org/eng/qa/*"]
  watcher:
    reports_to: pm
    budget: 1000
    model: scripted
    subscribe: ["org/*/metrics"]
"""

EXHAUST_ORG = """\
org: journey-budget-exhaust
roles:
  dev:
    reports_to: null
    budget: 100
    model: scripted
"""

EXHAUST_TURNS = """\
dev:
  - {action: spend, amount: 60}
  - {action: spend, amount: 40}
  - {action: deliver, status: success, artifact: should-not-run}
"""

TEAM_BUDGET_ORG = """\
org: journey-team-budget
roles:
  pm:
    reports_to: null
    budget: 50
    model: scripted
  dev:
    reports_to: pm
    budget: 100
    model: scripted
  qa:
    reports_to: pm
    budget: 100
    model: scripted
"""

TEAM_BUDGET_TURNS = """\
pm:
  - {action: spend, amount: 10}
  - {action: delegate, to: dev, goal: 写代码, acceptance: 能跑}
  - {action: wait}
  - {action: accept}
  - {action: deliver, status: success, artifact: coordination-1}
dev:
  - {action: spend, amount: 60}
  - {action: deliver, status: success, artifact: login-1}
"""


def test_channel_routing_and_wildcards_journey(installed: Installed, tmp_path: Path) -> None:
    """用户从 CLI 发布消息，按订阅表达式查看谁收到，并确认发布不会创建任务。"""
    org = _write(tmp_path / "channels-org.yaml", CHANNEL_ORG)

    with _repl(
        installed,
        [
            "run",
            str(org),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--json",
        ],
        cwd=tmp_path,
    ) as session:
        assert session.command("publish org/eng/dev/build '{\"ok\": true}'") == {
            "published": "org/eng/dev/build"
        }
        assert session.command("received dev") == [{"channel": "org/eng/dev/build", "body": {"ok": True}}]
        assert session.command("received qa") == []
        assert session.command("received watcher") == []

        session.command("publish org/eng/qa/report '{\"passed\": 12}'")
        assert session.command("received qa") == [{"channel": "org/eng/qa/report", "body": {"passed": 12}}]

        session.command("publish org/eng/metrics '{\"n\": 1}'")
        session.command("publish org/metrics '{\"n\": 2}'")
        assert session.command("received watcher") == [{"channel": "org/eng/metrics", "body": {"n": 1}}]

        # pm 订阅 org/**，四条消息全部收到；dev 只收到自己的那条。
        assert [item["channel"] for item in session.command("received pm")] == [
            "org/eng/dev/build",
            "org/eng/qa/report",
            "org/eng/metrics",
            "org/metrics",
        ]
        assert [item["channel"] for item in session.command("received dev")] == ["org/eng/dev/build"]
        # 频道消息只是投递，不触发 agent 回合，也不产生任务。
        assert session.command("tasks") == {}
        session.send("quit")


def test_budget_exhaustion_over_http_journey(installed: Installed, tmp_path: Path) -> None:
    """外部系统经 HTTP 提交任务，预算耗尽后任务失败且用量明细可查询。"""
    org = _write(tmp_path / "exhaust-org.yaml", EXHAUST_ORG)
    turns = _write(tmp_path / "exhaust-turns.yaml", EXHAUST_TURNS)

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
        status, created = _request(
            f"{url}/tasks",
            method="POST",
            payload={"goal": "花光预算", "acceptance": "不应完成", "to": "dev"},
        )
        assert status == 202, created
        failed = _wait_http_task(url, created["task"])
        assert failed["state"] == "failed"
        assert failed["failure_reason"] == "budget_exhausted"
        assert failed["result"] is None

        status, usage = _request(f"{url}/usage?agent=dev")
        assert status == 200
        assert usage["used"] == 100
        assert usage["limit"] == 100
        assert usage["remaining"] == 0
        assert usage["spend"] == 100
        assert usage["model_calls"] == 2
        assert usage["model_cost"] == 0
        assert usage["utilization"] == pytest.approx(1.0)

        # /budget 是 /usage 的兼容别名，同样返回明细；未知 agent 是稳定错误码。
        status, alias = _request(f"{url}/budget?agent=dev")
        assert status == 200
        assert alias["used"] == 100
        assert alias["spend"] == 100
        status, error = _request(f"{url}/usage?agent=nobody")
        assert status == 400
        assert error["error"] == "unknown_agent"

        # 预算已耗尽时再次提交不会消耗新的模型调用，任务直接失败。
        status, again = _request(
            f"{url}/tasks",
            method="POST",
            payload={"goal": "再试一次", "acceptance": "也不应完成", "to": "dev"},
        )
        assert status == 202, again
        second = _wait_http_task(url, again["task"])
        assert second["state"] == "failed"
        assert second["failure_reason"] == "budget_exhausted"
        status, after = _request(f"{url}/usage?agent=dev")
        assert status == 200
        assert after["model_calls"] == 2
        assert after["used"] == 100


def test_team_budget_usage_and_replay_journey(installed: Installed, tmp_path: Path) -> None:
    """人类 → pm → dev：spend 与模型调用计入各角色和全组织，导出后可回放。"""
    org = _write(tmp_path / "team-org.yaml", TEAM_BUDGET_ORG)
    turns = _write(tmp_path / "team-turns.yaml", TEAM_BUDGET_TURNS)
    recording = tmp_path / "team-run.json"

    with _repl(
        installed,
        [
            "run",
            str(org),
            "--script",
            str(turns),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--export",
            str(recording),
            "--json",
        ],
        cwd=tmp_path,
    ) as session:
        created = session.command("submit --to pm --acceptance 可以登录 交付登录功能")
        root_id = created["task"]
        root = _wait_task(session, root_id, lambda item: item["state"] == "succeeded")
        assert root["children"]
        child_id = root["children"][0]
        child = session.command(f"task {child_id}")
        assert child["state"] == "succeeded"
        assert child["result"] == {"artifact": "login-1"}

        assert session.command("budget pm") == {"used": 10, "limit": 50}
        assert session.command("budget dev") == {"used": 60, "limit": 100}
        assert session.command("budget qa") == {"used": 0, "limit": 100}
        assert session.command("budget") == {"used": 70, "limit": 250}

        dev = session.command("usage dev")
        assert dev["used"] == 60
        assert dev["limit"] == 100
        assert dev["remaining"] == 40
        assert dev["spend"] == 60
        assert dev["model_calls"] == 2
        assert dev["model_cost"] == 0
        assert dev["utilization"] == pytest.approx(0.6)

        total = session.command("usage")
        assert total["used"] == 70
        assert total["limit"] == 250
        assert total["remaining"] == 180
        assert total["spend"] == 70
        assert total["model_calls"] == 7
        assert total["utilization"] == pytest.approx(0.28)
        session.send("quit")

    assert recording.is_file(), "预算旅程没有导出录制"
    replay = _run(
        [str(installed.platoon), "replay", str(recording), "--json"],
        cwd=tmp_path,
    )
    assert replay.returncode == 0, _output(replay)
    summary = json.loads(replay.stdout)
    assert summary["verified"] is True
    assert summary["tasks"][root_id]["state"] == "succeeded"


def _membership_json(installed: Installed, args: list[str], *, cwd: Path) -> Any:
    """执行一次已安装的成员命令，断言退出码 0 并解析 JSON。"""
    result = _run([str(installed.platoon), *args], cwd=cwd)
    assert result.returncode == 0, _output(result)
    return json.loads(result.stdout)


def _membership_denied(
    installed: Installed, args: list[str], *, cwd: Path, code: str
) -> subprocess.CompletedProcess[str]:
    """越权或非法操作：退出码 2，stderr 带稳定错误码，不产生副作用。"""
    result = _run([str(installed.platoon), *args], cwd=cwd)
    assert result.returncode == 2, _output(result)
    assert code in result.stderr, _output(result)
    return result


def test_membership_roles_and_permissions_journey(installed: Installed, tmp_path: Path) -> None:
    """组织成员名册与权限矩阵：member 越权邀请、admin 改角色都被拒绝（F-MEMBER-001/002）。"""
    org = _write(tmp_path / "members-org.yaml", MEMBERSHIP_ORG)
    rec = tmp_path / "recordings"

    matrix = _membership_json(
        installed,
        ["permissions", str(org), "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert "member.role" in matrix["roles"]["owner"]
    assert "member.role" not in matrix["roles"]["admin"]
    assert "member.invite" in matrix["roles"]["admin"]
    assert "member.invite" not in matrix["roles"]["member"]
    assert "audit.read" not in matrix["roles"]["member"]
    assert matrix["own_only"] == ["task.cancel"]

    members = _membership_json(
        installed,
        ["members", str(org), "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert list(members) == ["alice", "bob", "carol"]
    assert members["alice"] == {
        "name": "alice",
        "role": "owner",
        "display_name": "Alice",
        "joined_at": members["alice"]["joined_at"],
        "invited_by": None,
    }
    assert members["bob"]["role"] == "admin"
    assert members["carol"]["role"] == "member"

    # member 不能邀请；admin 不能修改角色；两者都不能留下新成员。
    _membership_denied(
        installed,
        ["invite", str(org), "dave", "--as", "carol", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
        code="permission_denied",
    )
    _membership_denied(
        installed,
        ["role", str(org), "carol", "admin", "--as", "bob", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
        code="permission_denied",
    )
    unchanged = _membership_json(
        installed,
        ["members", str(org), "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert "dave" not in unchanged
    assert unchanged["carol"]["role"] == "member"

    # admin 可以邀请普通成员，但不能创建 owner 邀请。
    invited = _membership_json(
        installed,
        ["invite", str(org), "dave", "--as", "bob", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert invited["status"] == "pending"
    assert invited["invited_by"] == "bob"
    assert invited["token"].startswith("inv_")
    _membership_denied(
        installed,
        [
            "invite",
            str(org),
            "eve",
            "--role",
            "owner",
            "--as",
            "bob",
            "--record-dir",
            str(rec),
            "--json",
        ],
        cwd=tmp_path,
        code="permission_denied",
    )


def test_invite_accept_role_change_and_remove_journey(installed: Installed, tmp_path: Path) -> None:
    """邀请 → 接受 → owner 提升角色 → admin 移除；撤销的邀请不能再接受（F-MEMBER-003/004）。"""
    org = _write(tmp_path / "members-org.yaml", MEMBERSHIP_ORG)
    rec = tmp_path / "recordings"

    invited = _membership_json(
        installed,
        [
            "invite",
            str(org),
            "dave",
            "--role",
            "member",
            "--ttl",
            "3600",
            "--as",
            "bob",
            "--record-dir",
            str(rec),
            "--json",
        ],
        cwd=tmp_path,
    )
    pending = _membership_json(
        installed,
        ["invitations", str(org), "--status", "pending", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert [item["name"] for item in pending] == ["dave"]

    accepted = _membership_json(
        installed,
        ["accept", str(org), invited["token"], "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert accepted["name"] == "dave"
    assert accepted["role"] == "member"
    assert accepted["invited_by"] == "bob"
    assert accepted["joined_at"]

    promoted = _membership_json(
        installed,
        ["role", str(org), "dave", "admin", "--as", "alice", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert promoted["role"] == "admin"
    members = _membership_json(
        installed,
        ["members", str(org), "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert members["dave"]["role"] == "admin"

    erin = _membership_json(
        installed,
        ["invite", str(org), "erin", "--as", "bob", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    revoked = _membership_json(
        installed,
        ["revoke", str(org), erin["token"], "--as", "bob", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert revoked["status"] == "revoked"
    assert revoked["revoked_by"] == "bob"
    _membership_denied(
        installed,
        ["accept", str(org), erin["token"], "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
        code="invitation_not_pending",
    )

    removed = _membership_json(
        installed,
        ["remove", str(org), "dave", "--as", "bob", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert removed["name"] == "dave"
    remaining = _membership_json(
        installed,
        ["members", str(org), "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert "dave" not in remaining
    assert "erin" not in remaining


def test_audit_cli_traces_membership_actions(installed: Installed, tmp_path: Path) -> None:
    """审计旅程：邀请、越权和改角色都可按动作/成员/结果过滤，member 不能读审计（F-MEMBER-005）。"""
    org = _write(tmp_path / "members-org.yaml", MEMBERSHIP_ORG)
    rec = tmp_path / "recordings"

    invited = _membership_json(
        installed,
        ["invite", str(org), "dave", "--as", "bob", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    _membership_json(
        installed,
        ["accept", str(org), invited["token"], "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    _membership_denied(
        installed,
        ["invite", str(org), "eve", "--as", "carol", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
        code="permission_denied",
    )
    _membership_json(
        installed,
        ["role", str(org), "dave", "admin", "--as", "alice", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )

    entries = _membership_json(
        installed,
        ["audit", str(org), "--as", "bob", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    keys = {"seq", "at", "actor", "action", "target", "outcome", "detail"}
    assert all(keys <= set(entry) for entry in entries)
    assert [entry["seq"] for entry in entries] == sorted(entry["seq"] for entry in entries)
    actions = {(entry["actor"], entry["action"], entry["target"], entry["outcome"]) for entry in entries}
    assert ("bob", "member.invite", "dave", "ok") in actions
    assert ("carol", "member.invite", "eve", "denied") in actions
    assert ("alice", "member.role", "dave", "ok") in actions
    assert all(entry["at"] for entry in entries)

    invites = _membership_json(
        installed,
        ["audit", str(org), "--as", "bob", "--action", "member.invite", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert {entry["action"] for entry in invites} == {"member.invite"}
    assert {entry["outcome"] for entry in invites} == {"ok", "denied"}

    denied = _membership_json(
        installed,
        ["audit", str(org), "--as", "bob", "--outcome", "denied", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert len(denied) == 1
    assert denied[0]["actor"] == "carol"
    assert denied[0]["target"] == "eve"

    for_target = _membership_json(
        installed,
        ["audit", str(org), "--as", "bob", "--target", "dave", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert {entry["action"] for entry in for_target} == {
        "member.invite",
        "member.accept",
        "member.role",
    }

    latest = _membership_json(
        installed,
        ["audit", str(org), "--as", "bob", "--limit", "1", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert len(latest) == 1
    assert latest[0]["seq"] == entries[-1]["seq"]
    assert latest[0]["action"] == "member.role"

    _membership_denied(
        installed,
        ["audit", str(org), "--as", "carol", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
        code="permission_denied",
    )


def test_member_submit_task_and_owner_audit_journey(installed: Installed, tmp_path: Path) -> None:
    """组织角色 E2E：member 以自己身份下发任务，任务归属、审计与回放都保留该成员（F-MEMBER-001/005）。"""
    org = _write(tmp_path / "members-org.yaml", MEMBERSHIP_ORG)
    turns = _write(tmp_path / "members-turns.yaml", MEMBERSHIP_TURNS)
    rec = tmp_path / "recordings"
    recording = tmp_path / "member-run.json"

    result = _run(
        [
            str(installed.platoon),
            "run",
            str(org),
            "--script",
            str(turns),
            "--record-dir",
            str(rec),
            "--submit",
            "整理组织角色权限矩阵",
            "--acceptance",
            "任务归属与审计都落到 carol",
            "--to",
            "pm",
            "--as",
            "carol",
            "--wait",
            "5",
            "--wait-state",
            "succeeded",
            "--export",
            str(recording),
            "--json",
        ],
        cwd=tmp_path,
    )
    assert result.returncode == 0, _output(result)
    task = json.loads(result.stdout)
    assert task["state"] == "succeeded"
    assert task["issuer"] == "carol"
    assert task["assignee"] == "pm"
    assert task["result"] == {"artifact": "member-task-1"}
    assert recording.is_file(), "成员下发任务后没有导出录制"

    # owner 能读到这次提交；普通 member 没有审计权限。
    entries = _membership_json(
        installed,
        ["audit", str(org), "--as", "alice", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    submits = [entry for entry in entries if entry["action"] == "task.submit"]
    assert len(submits) == 1
    assert submits[0]["actor"] == "carol"
    assert submits[0]["target"] == task["id"]
    assert submits[0]["outcome"] == "ok"
    _membership_denied(
        installed,
        ["audit", str(org), "--as", "carol", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
        code="permission_denied",
    )

    replay = _run(
        [str(installed.platoon), "replay", str(recording), "--json"],
        cwd=tmp_path,
    )
    assert replay.returncode == 0, _output(replay)
    summary = json.loads(replay.stdout)
    assert summary["verified"] is True
    assert summary["tasks"][task["id"]]["issuer"] == "carol"
    assert summary["tasks"][task["id"]]["state"] == "succeeded"
