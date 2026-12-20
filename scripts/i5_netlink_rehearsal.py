#!/usr/bin/env python3
"""P92 I5 网络全家桶链路排练：隧道 → 策略/整形/转发 → 证书 → 审计 → 分享。

排练始终启动真实 ``platoon serve`` HTTP 服务并开启 tracekit；I5 的八个网络服务
（quicktunnel、cake-control、tun-cake、fwdstack、certwarden、certmesh、logboat、
gopaste）尚未形成可运行的真实全链，因此统一用明确标注的进程内合同替身提供 I2
接口（/healthz、Prometheus 文本 /metrics、/version、/api/trace/tail）与链路动作，
报告逐项保留 ``contract_double`` 标记。可选传入真实 ``tun-cake`` 二进制运行
``netlink check``，验证生成的 chain registry、八跳 Prometheus 指标与共享 trace
文件契约；可选传入真实 ``certwarden``（warden-server）与 ``cake-control`` 二进制
运行独立边界探针，用隔离临时配置验证健康、就绪、认证与 Prometheus 指标的表面契约
并记录与 I2 统一契约的差异；可选传入真实 ``fwdstack`` 二进制运行数据面边界探针，
校验版本、平台信息、配置校验/回显与有界生命周期/tracekit NDJSON，并记录其缺少 HTTP
标准接口的契约差异。真实检查器与探针均不替代八个链路跳，也不代表八个网络服务真实。

演练链路：

1. 启动 platoon、八个合同替身并生成 tun-cake netlink 兼容的 chain registry；
2. 用同一个 trace id / chain id 顺序执行八跳并收集各跳产物；
3. 验证八跳 tracekit 事件均带相同 trace id 与 chain id；传入 ``--tun-cake`` 时
   由真实 tun-cake 二进制执行 ``netlink check`` 校验同一注册表；
4. 在指定跳注入一次 503 故障，确认链路停在故障跳并写入 audit.fault；
5. 脚本调用真实 platoon ``POST /api/redispatch`` 重派工作包；
6. 从 platoon trace 尾部定位 ``platoon.redispatch``、trace id 与任务 ID，
   logboat 替身同时记录 ``netlink.redispatch``；
7. platoon 重派任务执行并交付 ``i5-netlink-repair``；
8. 清除故障后重放整条链路成功，且 platoon 仅收到一次重派任务；
9. 八跳恢复全健康，重派事件与 trace 仍可回溯；
10. 传入 ``--certwarden`` / ``--cake-control`` 时追加对应真实服务边界探针检查，
    校验健康、就绪、认证、指标表面契约并记录接口差异，八跳仍保持合同替身；
    传入 ``--fwdstack`` 时追加真实 fwdstack 数据面边界探针，校验 CLI 版本/平台/配置/
    有界生命周期与 tracekit 事件并记录缺少 HTTP 标准接口的差异；
    传入 ``--tun-cake-probe`` / ``--agent-runtime`` / ``--agent-fleet`` 时追加对应的独立
    真实边界探针，校验 HTTP/认证/指标/tracekit 表面契约并记录与 I2 标准接口的差异；
    传入 ``--tracekit`` 时由真实 tracekit CLI 对聚合的 platoon 与合同替身 NDJSON 运行
    ``version`` / ``stats`` / ``query`` / ``tail``，校验八跳重放、故障注入、重派与
    trace 快照可被真实工具查询，八跳仍全部为合同替身；P95 追加 ``_trace_contract_evidence``
    核对三 trace 的 NDJSON 记录字段、逐跳事件序列、完整事件集合与 platoon.redispatch 契约。

用法::

    python scripts/i5_netlink_rehearsal.py --contract-doubles
    python scripts/i5_netlink_rehearsal.py --contract-doubles --json
    python scripts/i5_netlink_rehearsal.py --contract-doubles \\
        --tun-cake /tmp/opencode/p89-bin/tun-cake --require-real
    python scripts/i5_netlink_rehearsal.py --contract-doubles \\
        --certwarden /tmp/opencode/p89-bin/warden-server \\
        --cake-control /tmp/opencode/p89-bin/cake-control
    python scripts/i5_netlink_rehearsal.py --fault-hop gopaste --report /tmp/i5.md
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import json
import os
import platform
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPORT = ROOT / "docs" / "acceptance" / "p92-i5-tracekit-probe-report.md"
CHAIN_ID = "i5-netlink"
TERMINAL_STATES = {"succeeded", "failed", "cancelled"}
# 并行子排练与宿主其他进程共享临时端口段；端口在“挑空闲端口→实际 bind”之间可能被抢占，
# 启动阶段对 EADDRINUSE 做有限重试，避免负载下偶发排练失败。
PORT_BIND_ATTEMPTS = 5

# 顺序严格对应 I5 演示链路：隧道 → 控制策略 → 整形 → 转发 → 公网证书 →
# 私网身份 → 审计 → 内容分享。
HOPS: tuple[tuple[str, str], ...] = (
    ("quicktunnel", "tunnel"),
    ("cake-control", "control-plane"),
    ("tun-cake", "shaper"),
    ("fwdstack", "forwarder"),
    ("certwarden", "public-ca"),
    ("certmesh", "private-identity"),
    ("logboat", "audit"),
    ("gopaste", "share"),
)
HOP_NAMES = tuple(name for name, _ in HOPS)
HOP_ROLES = dict(HOPS)
ARTIFACTS = {
    "quicktunnel": "tunnel://public-edge/quicktunnel",
    "cake-control": "policy://activated/wan-egress",
    "tun-cake": "qdisc://cake/wan-egress",
    "fwdstack": "route://ipv4+ipv6/default",
    "certwarden": "cert://public/wildcard",
    "certmesh": "cert://mesh/service-identity",
    "logboat": "audit://chain/i5-netlink",
    "gopaste": "share://paste/i5-artifact",
}

ORG_SPEC = """\
org: i5-netlink-rehearsal
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
"""

ORG_SCRIPT = """\
pm:
  - {action: deliver, status: success, artifact: i5-netlink-repair}
"""


@dataclass
class Check:
    section: str
    title: str
    ok: bool
    detail: str


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _platoon_identity_ok(base_url: str) -> bool:
    """确认 ``base_url`` 上响应的确实是本次 platoon 服务，而不是被抢端口后的替身。

    并行排练共享临时端口段，“挑空闲端口 → 实际 bind”之间端口可能被别的进程抢占；
    ``PlatoonServer.start`` 会在冲突时换端口，调用方必须用**最新** ``base_url``，并用
    ``/health`` 的 platoon 身份字段（``ok`` + ``version`` + ``org``）确认对端身份。
    """
    status, body = _http_request(f"{base_url}/health", timeout=5.0)
    if status != 200:
        return False
    payload = _json(body)
    return (
        isinstance(payload, dict)
        and payload.get("ok") is True
        and bool(payload.get("version"))
        and isinstance(payload.get("roles"), list)
    )


def _http_request(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 3.0,
) -> tuple[int, str]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request_headers = {"Accept": "application/json, text/plain;q=0.9, */*;q=0.5"}
    if headers:
        request_headers.update(headers)
    if data is not None:
        request_headers["Content-Type"] = "application/json"
    request = Request(url, data=data, method=method, headers=request_headers)
    try:
        with urlopen(request, timeout=timeout) as response:
            return int(response.status), response.read().decode("utf-8", "replace")
    except HTTPError as exc:
        return int(exc.code), exc.read().decode("utf-8", "replace")
    except (URLError, OSError) as exc:
        return 0, str(exc)


def _json(text: str) -> Any:
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def _same_trace_id(value: Any, expected: str) -> bool:
    """比较 tracekit 规范化前后的 trace id（十进制或 0x 十六进制）。"""

    def _number(raw: Any) -> int | None:
        if not isinstance(raw, str):
            return None
        text = raw.strip()
        if not text:
            return None
        try:
            return int(text, 16) if text.lower().startswith("0x") else int(text, 10)
        except ValueError:
            return None

    left, right = _number(value), _number(expected)
    return left is not None and left == right


def _parse_trace_lines(text: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in text.splitlines():
        item = _json(line)
        if isinstance(item, dict):
            events.append(item)
    return events


def _wait_until(predicate: Any, *, timeout: float, interval: float, description: str) -> Any:
    deadline = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < deadline:
        try:
            value = predicate()
        except Exception as exc:  # pragma: no cover - 仅失败时用于诊断
            last = f"{type(exc).__name__}: {exc}"
        else:
            if value:
                return value
            last = value
        time.sleep(interval)
    raise RuntimeError(f"等待超时：{description}（最后状态：{last!r}）")


def _terminate(proc: subprocess.Popen[str] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    with contextlib.suppress(OSError):
        proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(OSError):
            proc.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=10)


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class HopState:
    """单个 I5 跳的合同替身状态与 tracekit NDJSON 记录。"""

    def __init__(self, *, name: str, role: str, trace_id: str, trace_path: Path) -> None:
        self.name = name
        self.role = role
        self.trace_id = trace_id
        self.trace_path = trace_path
        self.started = time.monotonic()
        self.lock = threading.Lock()
        self.fault = False
        self.requests = 0
        self.errors = 0
        self.steps = 0

    def set_fault(self, active: bool) -> None:
        with self.lock:
            self.fault = active
        self.emit(
            "fault.injected" if active else "fault.repaired",
            {"service": self.name, "fault": "step_503" if active else "none", "mode": "contract_double"},
            level="warn" if active else "info",
        )

    def emit(self, event: str, kv: dict[str, Any], *, level: str = "info") -> None:
        record = {
            "v": 1,
            "ts": _now(),
            "level": level,
            "trace": self.trace_id,
            "event": event,
            "kv": {"service": self.name, **kv},
        }
        line = json.dumps(record, ensure_ascii=False)
        with self.lock, self.trace_path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    def trace_text(self) -> str:
        try:
            return self.trace_path.read_text(encoding="utf-8")
        except OSError:
            return ""

    def snapshot(self) -> tuple[bool, int, int, float, int]:
        with self.lock:
            return (
                self.fault,
                self.requests,
                self.errors,
                max(time.monotonic() - self.started, 0.0),
                self.steps,
            )


class HopDouble:
    """I5 服务合同替身：I2 标准接口 + /i5/step + logboat 审计/重派事件。"""

    def __init__(self, *, name: str, role: str, port: int, trace_id: str, tmp: Path) -> None:
        self.name = name
        self.role = role
        self.port = port
        self.base_url = f"http://127.0.0.1:{port}"
        self.trace_path = "/api/trace/tail"
        self.trace_dir = tmp / "traces" / name
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.trace_file = self.trace_dir / f"{name}.ndjson"
        self.trace_file.write_text("", encoding="utf-8")
        self.state = HopState(name=name, role=role, trace_id=trace_id, trace_path=self.trace_file)
        self.mode = "contract_double"
        self.detail = f"in-process {role} health/metrics/trace contract double"
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        state = self.state

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:
                path = urlsplit(self.path).path
                fault, requests, errors, uptime, steps = state.snapshot()
                if path == "/healthz":
                    with state.lock:
                        state.requests += 1
                        if fault:
                            state.errors += 1
                    status = 503 if fault else 200
                    body = {
                        "ok": not fault,
                        "status": "fault_injected" if fault else "ok",
                        "uptime": round(uptime, 3),
                        "version": "0.1.0-i5-double",
                    }
                    self._send(status, "application/json; charset=utf-8", json.dumps(body))
                    return
                if path == "/metrics":
                    with state.lock:
                        state.requests += 1
                    body = (
                        "# TYPE requests_total counter\n"
                        f"requests_total {requests}\n"
                        "# TYPE errors_total counter\n"
                        f"errors_total {errors}\n"
                        "# TYPE latency_ms_p99 gauge\n"
                        "latency_ms_p99 1.0\n"
                        "# TYPE i5_hops_total counter\n"
                        f"i5_hops_total {steps}\n"
                    )
                    self._send(200, "text/plain; version=0.0.4; charset=utf-8", body)
                    return
                if path == "/version":
                    with state.lock:
                        state.requests += 1
                    self._send(
                        200,
                        "application/json; charset=utf-8",
                        json.dumps({"version": "0.1.0-i5-double", "service": state.name}),
                    )
                    return
                if path == "/api/trace/tail":
                    with state.lock:
                        state.requests += 1
                    self._send(200, "text/plain; charset=utf-8", state.trace_text())
                    return
                self._send(404, "application/json; charset=utf-8", '{"error":"not_found"}')

            def do_POST(self) -> None:
                path = urlsplit(self.path).path
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length).decode("utf-8", "replace")
                payload = _json(raw)
                if not isinstance(payload, dict):
                    self._send(400, "application/json; charset=utf-8", '{"error":"bad_request"}')
                    return
                if path == "/i5/step":
                    self._step(payload)
                    return
                if path == "/i5/audit-fault":
                    state.emit(
                        "audit.fault",
                        {
                            "chain_id": str(payload.get("chain_id", "")),
                            "fault_hop": str(payload.get("fault_hop", "")),
                            "fault": str(payload.get("fault", "step_503")),
                            "mode": "contract_double",
                        },
                        level="warn",
                    )
                    self._send(200, "application/json; charset=utf-8", '{"ok":true}')
                    return
                if path == "/i5/redispatch":
                    state.emit(
                        "netlink.redispatch",
                        {
                            "chain_id": str(payload.get("chain_id", "")),
                            "fault_hop": str(payload.get("fault_hop", "")),
                            "action": "redispatch",
                            "result": str(payload.get("result", "accepted")),
                            "task": str(payload.get("task", "")),
                            "mode": "contract_double",
                        },
                    )
                    self._send(200, "application/json; charset=utf-8", '{"ok":true}')
                    return
                self._send(404, "application/json; charset=utf-8", '{"error":"not_found"}')

            def _step(self, payload: dict[str, Any]) -> None:
                chain_id = str(payload.get("chain_id", ""))
                hop = str(payload.get("hop", state.name))
                with state.lock:
                    state.requests += 1
                    state.steps += 1
                    fault = state.fault
                if fault:
                    with state.lock:
                        state.errors += 1
                    state.emit(
                        "netlink.hop.failed",
                        {
                            "chain_id": chain_id,
                            "hop": hop,
                            "role": state.role,
                            "error": "fault_injected",
                            "status": 503,
                            "mode": "contract_double",
                        },
                        level="warn",
                    )
                    self._send(
                        503,
                        "application/json; charset=utf-8",
                        json.dumps({"ok": False, "hop": hop, "error": "fault_injected"}),
                    )
                    return
                state.emit(
                    "netlink.hop.start",
                    {
                        "chain_id": chain_id,
                        "hop": hop,
                        "role": state.role,
                        "mode": "contract_double",
                    },
                )
                artifact = ARTIFACTS[state.name]
                state.emit(
                    "netlink.hop.end",
                    {
                        "chain_id": chain_id,
                        "hop": hop,
                        "role": state.role,
                        "result": "ok",
                        "artifact": artifact,
                        "mode": "contract_double",
                    },
                )
                if state.name == "logboat":
                    state.emit(
                        "audit.chain",
                        {
                            "chain_id": chain_id,
                            "hop": hop,
                            "result": "ok",
                            "mode": "contract_double",
                        },
                    )
                self._send(
                    200,
                    "application/json; charset=utf-8",
                    json.dumps({"ok": True, "hop": hop, "artifact": artifact}),
                )

            def _send(self, status: int, content_type: str, body: str) -> None:
                data = body.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        last_error: OSError | None = None
        for _ in range(PORT_BIND_ATTEMPTS):
            try:
                server = _Server(("127.0.0.1", self.port), Handler)
            except OSError as exc:
                if exc.errno != errno.EADDRINUSE:
                    raise
                last_error = exc
                self.port = _free_port()
                self.base_url = f"http://127.0.0.1:{self.port}"
                continue
            self._server = server
            self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()
            return
        raise OSError(
            errno.EADDRINUSE,
            f"无法为合同替身 {self.name} 绑定空闲端口：{last_error}",
        )

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            if self._thread is not None:
                self._thread.join(timeout=3)
            self._server = None


class PlatoonServer:
    def __init__(
        self,
        *,
        port: int,
        tmp: Path,
        spec_path: Path,
        script_path: Path,
        log_path: Path,
    ) -> None:
        self.port = port
        self.tmp = tmp
        self.spec_path = spec_path
        self.script_path = script_path
        self.log_path = log_path
        self.base_url = f"http://127.0.0.1:{port}"
        self._proc: subprocess.Popen[str] | None = None
        self._log: Any = None

    def _listening_logged(self) -> bool:
        """确认日志里的 listening 行确实来自本次 platoon 子进程与当前端口。"""
        try:
            text = self.log_path.read_text(encoding="utf-8")
        except OSError:
            return False
        for line in text.splitlines():
            item = _json(line)
            if (
                isinstance(item, dict)
                and item.get("event") == "listening"
                and item.get("url") == self.base_url
            ):
                return True
        return False

    def start(self) -> None:
        self._log = self.log_path.open("w", encoding="utf-8")
        env = os.environ.copy()
        pythonpath = [str(ROOT / "src")]
        if env.get("PYTHONPATH"):
            pythonpath.append(env["PYTHONPATH"])
        env["PYTHONPATH"] = os.pathsep.join(pythonpath)
        for key in (
            "PLATOON_TRACE",
            "PLATOON_TRACE_DIR",
            "PLATOON_TRACE_PATH",
            "PLTN_TRACE",
            "PLTN_TRACE_DIR",
            "PLTN_TRACE_PATH",
            "PLATOON_TOKEN",
            "PLTN_TOKEN",
        ):
            env.pop(key, None)
        env["PLTN_TRACE_DIR"] = str(self.tmp / "platoon-trace")
        env["PLTN_TRACE_LEVEL"] = "info"
        last_detail = ""
        for attempt in range(PORT_BIND_ATTEMPTS):
            if self._log is None:
                self._log = self.log_path.open("w", encoding="utf-8")
            command = [
                sys.executable,
                "-m",
                "platoon",
                "serve",
                str(self.spec_path),
                "--script",
                str(self.script_path),
                "--record-dir",
                str(self.tmp / "recordings"),
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--json",
            ]
            self._proc = subprocess.Popen(
                command,
                cwd=self.tmp,
                env=env,
                text=True,
                stdout=self._log,
                stderr=self._log,
            )
            deadline = time.monotonic() + 45.0
            started = False
            while time.monotonic() < deadline:
                proc = self._proc
                if proc is None or proc.poll() is not None:
                    break
                if (
                    self._listening_logged()
                    and _http_request(f"{self.base_url}/healthz", timeout=5.0)[0] == 200
                ):
                    started = True
                    break
                time.sleep(0.01)
            if started:
                return
            detail = ""
            try:
                detail = " / ".join(
                    line.strip()
                    for line in self.log_path.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                )[-400:]
            except OSError:
                detail = ""
            last_detail = detail or "platoon serve 未在期限内报告 listening 或提前退出"
            self.stop()
            if attempt < PORT_BIND_ATTEMPTS - 1:
                self.port = _free_port()
                self.base_url = f"http://127.0.0.1:{self.port}"
        raise RuntimeError(f"等待超时：platoon serve 启动健康检查（最后状态：{last_detail}）")

    def stop(self) -> None:
        _terminate(self._proc)
        self._proc = None
        if self._log is not None:
            self._log.close()
            self._log = None


def _run_chain(
    chain_id: str,
    trace_id: str,
    doubles: dict[str, HopDouble],
) -> tuple[bool, list[str], str, dict[str, str], str]:
    artifacts: dict[str, str] = {}
    completed: list[str] = []
    for name, role in HOPS:
        double = doubles[name]
        status, body = _http_request(
            f"{double.base_url}/i5/step",
            method="POST",
            payload={
                "chain_id": chain_id,
                "trace_id": trace_id,
                "hop": name,
                "role": role,
            },
            timeout=10.0,
        )
        payload = _json(body)
        if status != 200 or not isinstance(payload, dict) or payload.get("ok") is not True:
            return False, completed, name, artifacts, f"HTTP {status}: {body.strip()}"
        completed.append(name)
        artifacts[name] = str(payload.get("artifact", ""))
    return True, completed, "", artifacts, ""


def _tail_events(double: HopDouble) -> list[dict[str, Any]]:
    status = 0
    text = ""
    for attempt in range(3):
        status, text = _http_request(f"{double.base_url}/api/trace/tail", timeout=10.0)
        if status == 200 or status != 0:
            break
        if attempt < 2:
            time.sleep(0.05 * (attempt + 1))
    if status != 200:
        return []
    return _parse_trace_lines(text)


def _trace_boundary_evidence(
    *,
    doubles: dict[str, HopDouble],
    trace_id: str,
    repaired_trace_id: str,
    redispatch_trace_id: str,
    platoon_events: list[dict[str, Any]],
    fault_hop: str,
    task_id: str,
    work_package: str,
) -> dict[str, Any]:
    """核对 I5 故障注入主 trace、修复重放 trace 与重派 trace 的事件边界。"""
    fault_index = HOP_NAMES.index(fault_hop)
    all_events: list[dict[str, Any]] = []
    for name, _ in HOPS:
        all_events.extend(_tail_events(doubles[name]))
    main_events = [event for event in all_events if _same_trace_id(event.get("trace"), trace_id)]
    repaired_events = [event for event in all_events if _same_trace_id(event.get("trace"), repaired_trace_id)]

    main_counts = {name: {"start": 0, "end": 0, "failed": 0} for name in HOP_NAMES}
    repaired_counts = {name: {"start": 0, "end": 0, "failed": 0} for name in HOP_NAMES}
    boundary_ok = True
    main_hop_events = 0
    repaired_hop_events = 0

    for event in main_events:
        name = str(event.get("event") or "")
        if name not in {"netlink.hop.start", "netlink.hop.end", "netlink.hop.failed"}:
            continue
        main_hop_events += 1
        kv = event.get("kv") if isinstance(event.get("kv"), dict) else {}
        hop = str(kv.get("hop") or "")
        if hop not in main_counts or kv.get("chain_id") != CHAIN_ID:
            boundary_ok = False
            continue
        if name == "netlink.hop.start":
            main_counts[hop]["start"] += 1
        elif name == "netlink.hop.end":
            main_counts[hop]["end"] += 1
        else:
            main_counts[hop]["failed"] += 1
            if hop != fault_hop or str(kv.get("status")) != "503":
                boundary_ok = False

    repaired_failed_events = 0
    for event in repaired_events:
        name = str(event.get("event") or "")
        if name not in {"netlink.hop.start", "netlink.hop.end", "netlink.hop.failed"}:
            continue
        repaired_hop_events += 1
        kv = event.get("kv") if isinstance(event.get("kv"), dict) else {}
        hop = str(kv.get("hop") or "")
        if hop not in repaired_counts or kv.get("chain_id") != CHAIN_ID:
            boundary_ok = False
            continue
        if name == "netlink.hop.start":
            repaired_counts[hop]["start"] += 1
        elif name == "netlink.hop.end":
            repaired_counts[hop]["end"] += 1
        else:
            repaired_counts[hop]["failed"] += 1
            repaired_failed_events += 1
            boundary_ok = False

    for index, name in enumerate(HOP_NAMES):
        if index < fault_index:
            expected_main = (2, 2, 0)
        elif index == fault_index:
            expected_main = (1, 1, 1)
        else:
            expected_main = (1, 1, 0)
        counts = main_counts[name]
        if (counts["start"], counts["end"], counts["failed"]) != expected_main:
            boundary_ok = False
        repaired = repaired_counts[name]
        if (repaired["start"], repaired["end"], repaired["failed"]) != (1, 1, 0):
            boundary_ok = False

    main_start_events = sum(item["start"] for item in main_counts.values())
    main_end_events = sum(item["end"] for item in main_counts.values())
    main_failed_events = sum(item["failed"] for item in main_counts.values())
    repaired_start_events = sum(item["start"] for item in repaired_counts.values())
    repaired_end_events = sum(item["end"] for item in repaired_counts.values())
    expected_main_hops = 17 + 2 * fault_index

    main_audit_fault = [
        event
        for event in main_events
        if event.get("event") == "audit.fault"
        and isinstance(event.get("kv"), dict)
        and event["kv"].get("chain_id") == CHAIN_ID
        and event["kv"].get("fault_hop") == fault_hop
    ]
    main_netlink_redispatch = [
        event
        for event in main_events
        if event.get("event") == "netlink.redispatch"
        and isinstance(event.get("kv"), dict)
        and event["kv"].get("chain_id") == CHAIN_ID
        and event["kv"].get("fault_hop") == fault_hop
        and event["kv"].get("task") == task_id
    ]
    repaired_audit_chain = [
        event
        for event in repaired_events
        if event.get("event") == "audit.chain"
        and isinstance(event.get("kv"), dict)
        and event["kv"].get("chain_id") == CHAIN_ID
    ]
    redispatch_trace_events = [
        event
        for event in platoon_events
        if event.get("event") == "platoon.redispatch"
        and _same_trace_id(event.get("trace"), redispatch_trace_id)
        and isinstance(event.get("kv"), dict)
        and event["kv"].get("work_package") == work_package
        and event["kv"].get("task") == task_id
    ]
    trace_separation_ok = (
        bool(trace_id)
        and bool(repaired_trace_id)
        and bool(redispatch_trace_id)
        and not _same_trace_id(trace_id, repaired_trace_id)
        and not _same_trace_id(trace_id, redispatch_trace_id)
        and not _same_trace_id(repaired_trace_id, redispatch_trace_id)
    )
    ok = (
        boundary_ok
        and main_hop_events == expected_main_hops
        and main_failed_events == 1
        and len(main_audit_fault) == 1
        and len(main_netlink_redispatch) == 1
        and repaired_hop_events == len(HOPS) * 2
        and repaired_start_events == len(HOPS)
        and repaired_end_events == len(HOPS)
        and repaired_failed_events == 0
        and len(repaired_audit_chain) == 1
        and len(redispatch_trace_events) == 1
        and trace_separation_ok
    )
    return {
        "ok": ok,
        "fault_hop": fault_hop,
        "main_trace_id": trace_id,
        "repaired_trace_id": repaired_trace_id,
        "redispatch_trace_id": redispatch_trace_id,
        "main_hop_events": main_hop_events,
        "main_start_events": main_start_events,
        "main_end_events": main_end_events,
        "main_failed_events": main_failed_events,
        "main_audit_fault_events": len(main_audit_fault),
        "main_netlink_redispatch_events": len(main_netlink_redispatch),
        "repaired_hop_events": repaired_hop_events,
        "repaired_start_events": repaired_start_events,
        "repaired_end_events": repaired_end_events,
        "repaired_failed_events": repaired_failed_events,
        "repaired_audit_chain_events": len(repaired_audit_chain),
        "redispatch_trace_events": len(redispatch_trace_events),
        "trace_separation": trace_separation_ok,
    }


def _trace_contract_evidence(
    *,
    doubles: dict[str, HopDouble],
    trace_id: str,
    repaired_trace_id: str,
    redispatch_trace_id: str,
    platoon_events: list[dict[str, Any]],
    fault_hop: str,
    task_id: str,
    work_package: str,
    reason: str,
    detail: str,
) -> dict[str, Any]:
    """核对 I5 三 trace 的 NDJSON 事件字段契约、逐跳序列与事件集合。"""
    fault_index = HOP_NAMES.index(fault_hop)
    hop_event_names = {"netlink.hop.start", "netlink.hop.end", "netlink.hop.failed"}
    valid_levels = {"trace", "debug", "info", "warn", "error"}

    main_by_hop: dict[str, list[dict[str, Any]]] = {name: [] for name in HOP_NAMES}
    repaired_by_hop: dict[str, list[dict[str, Any]]] = {name: [] for name in HOP_NAMES}
    for name, _ in HOPS:
        events = _tail_events(doubles[name])
        main_by_hop[name] = [event for event in events if _same_trace_id(event.get("trace"), trace_id)]
        repaired_by_hop[name] = [
            event for event in events if _same_trace_id(event.get("trace"), repaired_trace_id)
        ]
    main_events = [event for name in HOP_NAMES for event in main_by_hop[name]]
    repaired_events = [event for name in HOP_NAMES for event in repaired_by_hop[name]]

    schema_errors: list[str] = []
    sequence_errors: list[str] = []
    event_count_errors: list[str] = []

    def _check_record(event: dict[str, Any], where: str) -> bool:
        if event.get("v") != 1:
            schema_errors.append(f"{where}: v 应为 1")
            return False
        ts = event.get("ts")
        if not isinstance(ts, str) or not ts.strip():
            schema_errors.append(f"{where}: 缺少 ts")
            return False
        if event.get("level") not in valid_levels:
            schema_errors.append(f"{where}: level 非法")
            return False
        trace = event.get("trace")
        if not isinstance(trace, str) or not trace:
            schema_errors.append(f"{where}: 缺少 trace")
            return False
        event_name = event.get("event")
        if not isinstance(event_name, str) or not event_name:
            schema_errors.append(f"{where}: 缺少 event")
            return False
        if not isinstance(event.get("kv"), dict):
            schema_errors.append(f"{where}: 缺少 kv 对象")
            return False
        return True

    for where, events in (("main", main_events), ("repaired", repaired_events)):
        for event in events:
            name = str(event.get("event") or "-")
            _check_record(event, f"{where}/{name}")

    def _counts(events: list[dict[str, Any]]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for event in events:
            name = str(event.get("event") or "")
            counts[name] = counts.get(name, 0) + 1
        return dict(sorted(counts.items()))

    main_counts = _counts(main_events)
    repaired_counts = _counts(repaired_events)
    main_extra_chain = 1 if fault_index > HOP_NAMES.index("logboat") else 0
    expected_main_counts = dict(
        sorted(
            {
                "audit.chain": 1 + main_extra_chain,
                "audit.fault": 1,
                "fault.injected": 1,
                "fault.repaired": 1,
                "netlink.hop.end": len(HOPS) + fault_index,
                "netlink.hop.failed": 1,
                "netlink.hop.start": len(HOPS) + fault_index,
                "netlink.redispatch": 1,
            }.items()
        )
    )
    expected_repaired_counts = {
        "audit.chain": 1,
        "netlink.hop.end": len(HOPS),
        "netlink.hop.start": len(HOPS),
    }
    if main_counts != expected_main_counts:
        event_count_errors.append(f"主 trace 事件计数 {main_counts} 应为 {expected_main_counts}")
    if repaired_counts != expected_repaired_counts:
        event_count_errors.append(f"修复 trace 事件计数 {repaired_counts} 应为 {expected_repaired_counts}")

    def _hop_sequence(events: list[dict[str, Any]]) -> list[str]:
        sequence: list[str] = []
        for event in events:
            name = str(event.get("event") or "")
            if name in hop_event_names:
                sequence.append(name.removeprefix("netlink.hop."))
        return sequence

    main_sequence_ok = True
    repaired_sequence_ok = True
    for index, name in enumerate(HOP_NAMES):
        if index < fault_index:
            expected_main_sequence = ["start", "end", "start", "end"]
        elif index == fault_index:
            expected_main_sequence = ["start", "end", "failed"]
        else:
            expected_main_sequence = ["start", "end"]
        actual_main_sequence = _hop_sequence(main_by_hop[name])
        if actual_main_sequence != expected_main_sequence:
            main_sequence_ok = False
            sequence_errors.append(
                f"主 trace {name} hop 序列 {actual_main_sequence} 应为 {expected_main_sequence}"
            )
        actual_repaired_sequence = _hop_sequence(repaired_by_hop[name])
        if actual_repaired_sequence != ["start", "end"]:
            repaired_sequence_ok = False
            sequence_errors.append(
                f"修复 trace {name} hop 序列 {actual_repaired_sequence} 应为 ['start', 'end']"
            )

    hop_schema_ok = True

    def _check_hop_event(event: dict[str, Any], *, expected_hop: str, where: str) -> None:
        nonlocal hop_schema_ok
        event_name = str(event.get("event") or "")
        kv = event.get("kv") if isinstance(event.get("kv"), dict) else {}
        expected_fields: list[tuple[str, Any]] = [
            ("service", expected_hop),
            ("hop", expected_hop),
            ("role", HOP_ROLES[expected_hop]),
            ("chain_id", CHAIN_ID),
            ("mode", "contract_double"),
        ]
        if event_name == "netlink.hop.end":
            expected_fields.extend([("result", "ok"), ("artifact", ARTIFACTS[expected_hop])])
        elif event_name == "netlink.hop.failed":
            expected_fields.extend([("error", "fault_injected")])
        for key, expected in expected_fields:
            if kv.get(key) != expected:
                hop_schema_ok = False
                schema_errors.append(
                    f"{where}/{expected_hop}/{event_name}: {key}={kv.get(key)!r} 应为 {expected!r}"
                )
        if event_name == "netlink.hop.failed" and str(kv.get("status")) != "503":
            hop_schema_ok = False
            schema_errors.append(f"{where}/{expected_hop}/{event_name}: status={kv.get('status')!r} 应为 503")

    for name, _ in HOPS:
        for event in main_by_hop[name]:
            if event.get("event") in hop_event_names:
                _check_hop_event(event, expected_hop=name, where="main")
        for event in repaired_by_hop[name]:
            if event.get("event") in hop_event_names:
                _check_hop_event(event, expected_hop=name, where="repaired")

    def _named(events: list[dict[str, Any]], event_name: str) -> list[dict[str, Any]]:
        return [event for event in events if event.get("event") == event_name]

    def _kv_matches(
        event: dict[str, Any],
        expected_fields: dict[str, Any],
        *,
        where: str,
    ) -> bool:
        kv = event.get("kv") if isinstance(event.get("kv"), dict) else {}
        matched = True
        for key, expected in expected_fields.items():
            if kv.get(key) != expected:
                matched = False
                schema_errors.append(f"{where}: {key}={kv.get(key)!r} 应为 {expected!r}")
        return matched

    auxiliary_schema_ok = True
    main_injected = _named(main_events, "fault.injected")
    if len(main_injected) == 1:
        auxiliary_schema_ok = (
            _kv_matches(
                main_injected[0],
                {
                    "service": fault_hop,
                    "fault": "step_503",
                    "mode": "contract_double",
                },
                where="main/fault.injected",
            )
            and auxiliary_schema_ok
        )
    else:
        auxiliary_schema_ok = False

    main_repaired_markers = _named(main_events, "fault.repaired")
    if len(main_repaired_markers) == 1:
        auxiliary_schema_ok = (
            _kv_matches(
                main_repaired_markers[0],
                {
                    "service": fault_hop,
                    "fault": "none",
                    "mode": "contract_double",
                },
                where="main/fault.repaired",
            )
            and auxiliary_schema_ok
        )
    else:
        auxiliary_schema_ok = False

    main_chains = _named(main_events, "audit.chain")
    repaired_chains = _named(repaired_events, "audit.chain")
    chain_expected = {
        "service": "logboat",
        "hop": "logboat",
        "chain_id": CHAIN_ID,
        "result": "ok",
        "mode": "contract_double",
    }
    for event in main_chains:
        auxiliary_schema_ok = (
            _kv_matches(event, chain_expected, where="main/audit.chain") and auxiliary_schema_ok
        )
    for event in repaired_chains:
        auxiliary_schema_ok = (
            _kv_matches(event, chain_expected, where="repaired/audit.chain") and auxiliary_schema_ok
        )

    main_audit_faults = _named(main_events, "audit.fault")
    for event in main_audit_faults:
        auxiliary_schema_ok = (
            _kv_matches(
                event,
                {
                    "service": "logboat",
                    "chain_id": CHAIN_ID,
                    "fault_hop": fault_hop,
                    "fault": "step_503",
                    "mode": "contract_double",
                },
                where="main/audit.fault",
            )
            and auxiliary_schema_ok
        )

    main_netlink_redispatches = _named(main_events, "netlink.redispatch")
    for event in main_netlink_redispatches:
        auxiliary_schema_ok = (
            _kv_matches(
                event,
                {
                    "service": "logboat",
                    "chain_id": CHAIN_ID,
                    "fault_hop": fault_hop,
                    "action": "redispatch",
                    "result": "accepted",
                    "task": task_id,
                    "mode": "contract_double",
                },
                where="main/netlink.redispatch",
            )
            and auxiliary_schema_ok
        )

    platoon_redispatches = [
        event
        for event in platoon_events
        if event.get("event") == "platoon.redispatch"
        and isinstance(event.get("kv"), dict)
        and event["kv"].get("work_package") == work_package
        and event["kv"].get("task") == task_id
    ]
    platoon_redispatch_schema_ok = len(platoon_redispatches) == 1
    if platoon_redispatch_schema_ok:
        event = platoon_redispatches[0]
        platoon_redispatch_schema_ok = (
            _check_record(event, "platoon/platoon.redispatch")
            and _same_trace_id(event.get("trace"), redispatch_trace_id)
            and _kv_matches(
                event,
                {
                    "work_package": work_package,
                    "reason": reason,
                    "service": fault_hop,
                    "detail": detail,
                    "task": task_id,
                    "result": "queued",
                },
                where="platoon/platoon.redispatch",
            )
        )
    if not platoon_redispatch_schema_ok:
        schema_errors.append("platoon.redispatch 字段契约不匹配")

    record_schema_ok = not schema_errors
    event_set_ok = not event_count_errors
    sequence_ok = not sequence_errors
    main_hop_start_events = len(_named(main_events, "netlink.hop.start"))
    main_hop_end_events = len(_named(main_events, "netlink.hop.end"))
    main_hop_failed_events = len(_named(main_events, "netlink.hop.failed"))
    repaired_hop_start_events = len(_named(repaired_events, "netlink.hop.start"))
    repaired_hop_end_events = len(_named(repaired_events, "netlink.hop.end"))
    repaired_hop_failed_events = len(_named(repaired_events, "netlink.hop.failed"))
    errors = [*schema_errors, *sequence_errors, *event_count_errors]
    return {
        "ok": (
            record_schema_ok
            and hop_schema_ok
            and auxiliary_schema_ok
            and platoon_redispatch_schema_ok
            and event_set_ok
            and main_sequence_ok
            and repaired_sequence_ok
            and sequence_ok
        ),
        "fault_hop": fault_hop,
        "main_trace_id": trace_id,
        "repaired_trace_id": repaired_trace_id,
        "redispatch_trace_id": redispatch_trace_id,
        "main_events": len(main_events),
        "repaired_events": len(repaired_events),
        "main_hop_start_events": main_hop_start_events,
        "main_hop_end_events": main_hop_end_events,
        "main_hop_failed_events": main_hop_failed_events,
        "main_audit_chain_events": len(main_chains),
        "main_fault_injected_events": len(main_injected),
        "main_fault_repaired_events": len(main_repaired_markers),
        "main_audit_fault_events": len(main_audit_faults),
        "main_netlink_redispatch_events": len(main_netlink_redispatches),
        "repaired_hop_start_events": repaired_hop_start_events,
        "repaired_hop_end_events": repaired_hop_end_events,
        "repaired_hop_failed_events": repaired_hop_failed_events,
        "repaired_audit_chain_events": len(repaired_chains),
        "platoon_redispatch_events": len(platoon_redispatches),
        "main_event_counts": main_counts,
        "repaired_event_counts": repaired_counts,
        "record_schema_ok": record_schema_ok,
        "hop_schema_ok": hop_schema_ok,
        "auxiliary_schema_ok": auxiliary_schema_ok,
        "platoon_redispatch_schema_ok": platoon_redispatch_schema_ok,
        "event_set_ok": event_set_ok,
        "main_sequence_ok": main_sequence_ok,
        "repaired_sequence_ok": repaired_sequence_ok,
        "schema_ok": (
            record_schema_ok and hop_schema_ok and auxiliary_schema_ok and platoon_redispatch_schema_ok
        ),
        "sequence_ok": sequence_ok and main_sequence_ok and repaired_sequence_ok,
        "schema_errors": len(schema_errors),
        "sequence_errors": len(sequence_errors),
        "event_count_errors": len(event_count_errors),
        "errors": errors,
    }


def _write_registry(path: Path, *, trace_id: str, doubles: dict[str, HopDouble]) -> None:
    registry = {
        "chain": CHAIN_ID,
        "trace_id": trace_id,
        "allow_partial": True,
        "hops": [
            {
                "name": name,
                "role": role,
                "url": doubles[name].base_url,
                "health_path": "/healthz",
                "metrics_path": "/metrics",
                "trace_dir": str(doubles[name].trace_dir),
                "required": True,
            }
            for name, role in HOPS
        ],
    }
    path.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _resolve_tun_cake(explicit: str | None, *, contract_doubles: bool) -> str | None:
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise ValueError(f"tun-cake 可执行文件不存在：{explicit}")
        return str(path.resolve())
    if contract_doubles:
        return None
    found = shutil.which("tun-cake")
    return str(Path(found).resolve()) if found else None


def _run_tun_cake_check(
    binary: str,
    *,
    registry_path: Path,
    trace_id: str,
) -> tuple[bool, str, dict[str, Any]]:
    command = [
        binary,
        "netlink",
        "check",
        "-registry",
        str(registry_path),
        "-trace-id",
        trace_id,
        "-json",
    ]
    try:
        result = subprocess.run(command, text=True, capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"{type(exc).__name__}: {exc}", {}
    payload = _json(result.stdout)
    if result.returncode != 0 or not isinstance(payload, dict):
        detail = (result.stderr or result.stdout or "no output").strip().splitlines()
        return False, f"rc={result.returncode}; {' '.join(detail[-2:])}", {}
    hops = payload.get("hops") if isinstance(payload.get("hops"), list) else []
    failed = payload.get("failed") if isinstance(payload.get("failed"), list) else []
    ok = payload.get("ok") is True and not failed
    names = [str(item.get("hop", "")) for item in hops if isinstance(item, dict)]
    all_hops = all(name in names for name in HOP_NAMES)
    detail = (
        f"rc={result.returncode}; ok={payload.get('ok')}; hops={len(hops)}/{len(HOPS)}; "
        f"failed={','.join(str(item) for item in failed) or '-'}"
    )
    return ok and all_hops, detail, payload


def _resolve_service_binary(explicit: str | None, *, name: str) -> str | None:
    if not explicit:
        return None
    path = Path(explicit)
    if not path.is_file():
        raise ValueError(f"{name} 可执行文件不存在：{explicit}")
    return str(path.resolve())


def _probe_log_tail(path: Path, *, lines: int = 4) -> str:
    try:
        content = path.read_text(encoding="utf-8", errors="replace").strip().splitlines()
    except OSError:
        return "-"
    return " / ".join(line.strip() for line in content[-lines:]) or "-"


def _run_certwarden_probe(binary: str, *, tmp: Path) -> Check:
    section = "真实服务探针"
    title = "真实 certwarden warden-server 边界探针校验 liveness/readyz/Prometheus 指标并记录契约差异"
    probe_dir = tmp / "certwarden-probe"
    data_dir = probe_dir / "data"
    backup_dir = probe_dir / "backups"
    data_dir.mkdir(parents=True, exist_ok=True)
    backup_dir.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    config_path = probe_dir / "server.yaml"
    log_path = probe_dir / "server.log"
    config_path.write_text(
        "\n".join(
            [
                f'listen: "127.0.0.1:{port}"',
                f'public_url: "http://127.0.0.1:{port}"',
                f"data_dir: {json.dumps(str(data_dir))}",
                f"backup_dir: {json.dumps(str(backup_dir))}",
                f"admin_socket: {json.dumps(str(probe_dir / 'admin.sock'))}",
                'tls:\n  min_version: "1.3"',
                (
                    "distribution:\n"
                    '  token_ttl: "15m"\n'
                    '  refresh_ttl: "720h"\n'
                    '  enroll_ttl: "24h"\n'
                    "  encrypt_bundles: true\n"
                    '  request_signature_skew: "120s"'
                ),
                'alerts:\n  webhook_url: ""',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    for key in (
        "CERTWARDEN_TRACE_DIR",
        "CERTWARDEN_TRACE_PATH",
        "CERTWARDEN_TRACE_LEVEL",
    ):
        env.pop(key, None)
    env["CERTWARDEN_TRACE"] = "off"
    base = f"http://127.0.0.1:{port}"
    proc: subprocess.Popen[str] | None = None
    try:
        with log_path.open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(
                [binary, "serve", "--config", str(config_path)],
                cwd=probe_dir,
                env=env,
                text=True,
                stdout=log,
                stderr=log,
            )
            _wait_until(
                lambda: _http_request(f"{base}/healthz", timeout=1.0)[0] == 200,
                timeout=20.0,
                interval=0.01,
                description="certwarden serve 启动健康检查",
            )
        health_status, health_body = _http_request(f"{base}/healthz", timeout=2.0)
        ready_status, ready_body = _http_request(f"{base}/readyz", timeout=2.0)
        ready_payload = _json(ready_body)
        ready_checks: dict[str, str] = {}
        if isinstance(ready_payload, dict) and isinstance(ready_payload.get("checks"), list):
            for item in ready_payload["checks"]:
                if isinstance(item, dict) and item.get("name") is not None:
                    ready_checks[str(item["name"])] = str(item.get("status", ""))
        ready_required = ("database", "master_key", "token_signing_key")
        ready_ok = all(ready_checks.get(name) == "ok" for name in ready_required)
        ready_count = sum(1 for name in ready_required if ready_checks.get(name) == "ok")
        metrics_status, metrics_body = _http_request(f"{base}/metrics", timeout=2.0)
        metrics_prom = (
            metrics_status == 200
            and "# TYPE " in metrics_body
            and "certwarden_http_requests_total" in metrics_body
        )
        version_status, _ = _http_request(f"{base}/version", timeout=2.0)
        trace_status, _ = _http_request(f"{base}/api/trace/tail", timeout=2.0)
        gaps: list[str] = []
        if health_status == 200 and health_body.strip() == "ok":
            gaps.append("healthz-text")
        if version_status == 404:
            gaps.append("no-version")
        if trace_status == 404:
            gaps.append("no-trace-tail")
        ok = (
            health_status == 200
            and health_body.strip() == "ok"
            and ready_status == 200
            and isinstance(ready_payload, dict)
            and ready_payload.get("status") == "ready"
            and ready_ok
            and metrics_prom
            and version_status == 404
            and trace_status == 404
        )
        detail = (
            f"healthz={health_status}({health_body.strip() or '-'}); "
            f"readyz={ready_status}(status={'ready' if ready_status == 200 else '-'},"
            f"checks={ready_count}/{len(ready_required)}); "
            f"metrics={metrics_status}(prom={'yes' if metrics_prom else 'no'}); "
            f"version={version_status}; trace_tail={trace_status}; "
            f"contract_gap={'/'.join(gaps) or '-'}"
        )
        return Check(section, title, ok, detail)
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}; log={_probe_log_tail(log_path)}"
        return Check(section, title, False, detail)
    finally:
        _terminate(proc)


def _run_cake_control_probe(binary: str, *, tmp: Path) -> Check:
    section = "真实服务探针"
    title = "真实 cake-control 边界探针校验 Bearer 认证、/v1 路由与未激活 readyz 503 契约"
    probe_dir = tmp / "cake-control-probe"
    probe_dir.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    token = "p89-probe-token"
    config_path = probe_dir / "config.yaml"
    log_path = probe_dir / "cake-control.log"
    config_path.write_text(
        "\n".join(
            [
                f"db_path: {json.dumps(str(probe_dir / 'state.db'))}",
                f"socket: {json.dumps(str(probe_dir / 'control.sock'))}",
                f'listen: "127.0.0.1:{port}"',
                f'auth_token: "{token}"',
                "require_dataplane: false",
                'log_level: "info"',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    base = f"http://127.0.0.1:{port}"
    auth = {"Authorization": f"Bearer {token}"}
    proc: subprocess.Popen[str] | None = None
    try:
        with log_path.open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(
                [binary, "-config", str(config_path)],
                cwd=probe_dir,
                env=env,
                text=True,
                stdout=log,
                stderr=log,
            )
            _wait_until(
                lambda: _http_request(f"{base}/v1/healthz", headers=auth, timeout=1.0)[0] == 200,
                timeout=20.0,
                interval=0.01,
                description="cake-control 启动健康检查",
            )
        no_auth_status, no_auth_body = _http_request(f"{base}/v1/healthz", timeout=2.0)
        no_auth_payload = _json(no_auth_body)
        auth_status, auth_body = _http_request(f"{base}/v1/healthz", headers=auth, timeout=2.0)
        auth_payload = _json(auth_body)
        version_status, version_body = _http_request(f"{base}/v1/version", headers=auth, timeout=2.0)
        version_payload = _json(version_body)
        ready_status, ready_body = _http_request(f"{base}/v1/readyz", headers=auth, timeout=2.0)
        ready_payload = _json(ready_body)
        metrics_status, metrics_body = _http_request(f"{base}/metrics", headers=auth, timeout=2.0)
        metrics_prom = (
            metrics_status == 200 and "# TYPE " in metrics_body and "cake_control_build_info" in metrics_body
        )
        metrics_no_auth_status, _ = _http_request(f"{base}/metrics", timeout=2.0)
        top_health_status, _ = _http_request(f"{base}/healthz", headers=auth, timeout=2.0)
        top_version_status, _ = _http_request(f"{base}/version", headers=auth, timeout=2.0)
        trace_status, _ = _http_request(f"{base}/api/trace/tail", headers=auth, timeout=2.0)
        api_version = (
            str(version_payload.get("apiVersion") or "") if isinstance(version_payload, dict) else ""
        )
        ready_code = str(ready_payload.get("code") or "") if isinstance(ready_payload, dict) else ""
        ready_detail = str(ready_payload.get("detail") or "") if isinstance(ready_payload, dict) else ""
        no_auth_code = str(no_auth_payload.get("code") or "") if isinstance(no_auth_payload, dict) else ""
        gaps: list[str] = []
        if top_health_status == 404:
            gaps.append("v1-prefix")
        if no_auth_status == 401:
            gaps.append("bearer-auth")
        if ready_status == 503:
            gaps.append("readyz-503-before-policy")
        if trace_status == 404:
            gaps.append("no-trace-tail")
        ok = (
            no_auth_status == 401
            and isinstance(no_auth_payload, dict)
            and no_auth_payload.get("status") == 401
            and no_auth_code == "server.unauthorized"
            and auth_status == 200
            and isinstance(auth_payload, dict)
            and auth_payload.get("status") == "ok"
            and version_status == 200
            and api_version == "cake-control/v1"
            and isinstance(version_payload, dict)
            and bool(version_payload.get("version"))
            and ready_status == 503
            and ready_code == "server.not_ready"
            and "state=pending" in ready_detail
            and metrics_prom
            and metrics_no_auth_status == 401
            and top_health_status == 404
            and top_version_status == 404
            and trace_status == 404
        )
        detail = (
            f"noauth_healthz={no_auth_status}(code={no_auth_code or '-'}); "
            f"auth_healthz={auth_status}; version={version_status}(api={api_version or '-'}); "
            f"readyz={ready_status}(code={ready_code or '-'}); "
            f"metrics={metrics_status}(prom={'yes' if metrics_prom else 'no'}); "
            f"metrics_noauth={metrics_no_auth_status}; "
            f"top_healthz={top_health_status}; top_version={top_version_status}; "
            f"trace_tail={trace_status}; contract_gap={'/'.join(gaps) or '-'}"
        )
        return Check(section, title, ok, detail)
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}; log={_probe_log_tail(log_path)}"
        return Check(section, title, False, detail)
    finally:
        _terminate(proc)


def _run_cli(
    command: list[str], *, cwd: Path, env: dict[str, str], timeout: float = 15.0
) -> tuple[int, str, str]:
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            env=env,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", f"{type(exc).__name__}: {exc}"
    return result.returncode, result.stdout, result.stderr


def _run_fwdstack_probe(binary: str, *, tmp: Path) -> Check:
    section = "真实服务探针"
    title = "真实 fwdstack 数据面边界探针校验版本、平台、配置、有界生命周期与 tracekit 并记录 HTTP 契约差异"
    probe_dir = tmp / "fwdstack-probe"
    trace_dir = probe_dir / "trace"
    trace_dir.mkdir(parents=True, exist_ok=True)
    config_path = probe_dir / "fwdstack.yaml"
    log_path = probe_dir / "fwdstack.log"
    config_path.write_text(
        "\n".join(
            [
                "log_level: info",
                "trace: true",
                f"trace_path: {json.dumps(str(trace_dir / 'trace.ndjson'))}",
                "ifaces: []",
                "routes: []",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    env["FWDSTACK_CONFIG_DIR"] = str(probe_dir / "config")
    env["FWDSTACK_STATE_DIR"] = str(probe_dir / "state")
    version_rc, version_out, version_err = _run_cli([binary, "-version"], cwd=probe_dir, env=env)
    version_line = (version_out.strip().splitlines() or [""])[0]
    version_parts = version_line.split()
    version_ok = version_rc == 0 and len(version_parts) >= 2 and version_parts[0] == "fwdstack"
    platform_rc, platform_out, _ = _run_cli([binary, "-platform-info"], cwd=probe_dir, env=env)
    platform: dict[str, str] = {}
    for line in platform_out.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            platform[key.strip()] = value.strip()
    platform_required = ("goos", "goarch", "tun_backend", "config_dir", "state_dir", "shutdown_signals")
    platform_ok = platform_rc == 0 and all(platform.get(key) for key in platform_required)
    check_rc, check_out, check_err = _run_cli(
        [binary, "-config", str(config_path), "-check-config"], cwd=probe_dir, env=env
    )
    check_ok = check_rc == 0 and "configuration OK" in check_out
    print_rc, print_out, _ = _run_cli(
        [binary, "-config", str(config_path), "-print-config"], cwd=probe_dir, env=env
    )
    print_ok = print_rc == 0 and "trace: true" in print_out and "trace_path:" in print_out
    run_rc, run_out, run_err = _run_cli(
        [binary, "-config", str(config_path), "-run-for", "150ms"], cwd=probe_dir, env=env
    )
    run_ok = (
        run_rc == 0
        and "fwdstack: data plane started" in run_out
        and "forwarding=udp" in run_out
        and "fwdstack: data plane stopped (run_for_elapsed)" in run_out
    )
    listen_rc, _, listen_err = _run_cli([binary, "-listen", "127.0.0.1:0"], cwd=probe_dir, env=env)
    no_http_flag = listen_rc != 0
    trace_events: list[dict[str, Any]] = []
    for segment in sorted(trace_dir.glob("*.ndjson")):
        try:
            trace_events.extend(_parse_trace_lines(segment.read_text(encoding="utf-8")))
        except OSError:
            continue
    starts = [event for event in trace_events if event.get("event") == "dataplane.start"]
    stops = [event for event in trace_events if event.get("event") == "dataplane.stop"]
    trace_id = str(starts[0].get("trace") or "") if starts else ""
    trace_ok = (
        bool(starts)
        and bool(stops)
        and bool(trace_id)
        and trace_id.startswith("0x")
        and str(stops[-1].get("trace") or "") == trace_id
        and isinstance(starts[0].get("kv"), dict)
        and starts[0]["kv"].get("forwarding") == "udp"
        and (stops[-1].get("kv") or {}).get("reason") == "run_for_elapsed"
    )
    gaps = ["no-http-surface"]
    if no_http_flag:
        gaps.append("no-prometheus-metrics")
    if trace_ok:
        gaps.append("no-trace-tail")
    log_text = (
        f"version_rc={version_rc}; platform_rc={platform_rc}; check_rc={check_rc}; "
        f"print_rc={print_rc}; run_rc={run_rc}; version_err={version_err.strip() or '-'}; "
        f"check_err={check_err.strip() or '-'}; run_err={run_err.strip() or '-'}; "
        f"listen_err={listen_err.strip() or '-'}"
    )
    log_path.write_text(log_text + "\n", encoding="utf-8")
    ok = version_ok and platform_ok and check_ok and print_ok and run_ok and no_http_flag and trace_ok
    detail = (
        f"version={version_line if version_ok else '-'}; "
        f"platform={platform.get('goos', '-')}/{platform.get('goarch', '-')}"
        f"(tun={platform.get('tun_backend', '-') or '-'}); "
        f"check_config={'ok' if check_ok else 'fail'}; "
        f"print_config={'ok' if print_ok else 'fail'}; "
        f"run_for={'0' if run_rc == 0 else str(run_rc)}; "
        f"trace_events={len(trace_events)}; trace={trace_id or '-'}; "
        f"http_surface=none; contract_gap={'/'.join(gaps) or '-'}"
    )
    if not ok:
        detail += f"; log={_probe_log_tail(log_path)}"
    return Check(section, title, ok, detail)


def _run_tun_cake_probe(binary: str, *, tmp: Path) -> Check:
    section = "真实服务探针"
    title = "真实 tun-cake 数据面边界探针校验版本/配置/HTTP 健康/指标/状态与 tracekit 并记录标准接口差异"
    probe_dir = tmp / "tun-cake-probe"
    trace_dir = probe_dir / "trace"
    trace_dir.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    trace_id = f"0x{time.time_ns():016x}"
    iface = f"p91{os.getpid() % 10_000_000:07d}"
    log_path = probe_dir / "tun-cake.log"
    env = os.environ.copy()
    for key in ("PLTN_TRACE_ID", "PLTN_PARENT_SPAN_ID", "PLTN_CHAIN_ID", "PLTN_NODE"):
        env.pop(key, None)
    version_rc, version_out, _ = _run_cli([binary, "version"], cwd=probe_dir, env=env)
    version_line = (version_out.strip().splitlines() or [""])[0]
    version_ok = version_rc == 0 and bool(version_line) and any(ch.isdigit() for ch in version_line)
    config_rc, config_out, _ = _run_cli(
        [binary, "-rate", "100000000", "-flow", "triple"], cwd=probe_dir, env=env
    )
    config_ok = config_rc == 0 and "tun-cake configuration:" in config_out
    base = f"http://127.0.0.1:{port}"
    proc: subprocess.Popen[str] | None = None
    try:
        with log_path.open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(
                [
                    binary,
                    "-run",
                    "-tun",
                    iface,
                    "-metrics-listen",
                    f"127.0.0.1:{port}",
                    "-socket",
                    "",
                    "-trace-dir",
                    str(trace_dir),
                    "-trace-id",
                    trace_id,
                    "-chain-id",
                    CHAIN_ID,
                    "-rate",
                    "100000000",
                    "-stats-interval",
                    "25ms",
                ],
                cwd=probe_dir,
                env=env,
                text=True,
                stdout=log,
                stderr=log,
            )
            _wait_until(
                lambda: _http_request(f"{base}/healthz", timeout=1.0)[0] == 200,
                timeout=20.0,
                interval=0.01,
                description="tun-cake -run 启动健康检查",
            )
        health_status, health_body = _http_request(f"{base}/healthz", timeout=2.0)
        health_payload = _json(health_body)
        metrics_status, metrics_body = _http_request(f"{base}/metrics", timeout=2.0)
        status_status, status_body = _http_request(f"{base}/status", timeout=2.0)
        http_version_status, http_version_body = _http_request(f"{base}/version", timeout=2.0)
        trace_status, _ = _http_request(f"{base}/api/trace/tail", timeout=2.0)
        health_ok = (
            health_status == 200
            and isinstance(health_payload, dict)
            and health_payload.get("ok") is True
            and health_payload.get("status") in {"ok", "ready"}
        )
        metrics_prom = (
            metrics_status == 200
            and "# TYPE " in metrics_body
            and "tun_cake_build_info" in metrics_body
            and "tun_cake_up" in metrics_body
        )
        status_payload = _json(status_body)
        http_version_payload = _json(http_version_body)
        status_ok = (
            status_status == 200
            and isinstance(status_payload, dict)
            and str(status_payload.get("version") or "") == version_line
        )
        http_version_ok = (
            http_version_status == 200
            and isinstance(http_version_payload, dict)
            and http_version_payload.get("service") == "tun-cake"
            and str(http_version_payload.get("version") or "") == version_line
        )
        _terminate(proc)
        run_rc = proc.returncode if proc is not None and proc.returncode is not None else 127
        trace_events: list[dict[str, Any]] = []
        for segment in sorted(trace_dir.glob("*.ndjson")):
            try:
                trace_events.extend(_parse_trace_lines(segment.read_text(encoding="utf-8")))
            except OSError:
                continue
        starts = [event for event in trace_events if event.get("event") == "session.start"]
        stops = [event for event in trace_events if event.get("event") == "session.stop"]
        observed_trace = str(starts[0].get("trace") or "") if starts else ""
        start_kv = starts[0].get("kv") if starts and isinstance(starts[0].get("kv"), dict) else {}
        stop_kv = stops[-1].get("kv") if stops and isinstance(stops[-1].get("kv"), dict) else {}
        trace_ok = (
            bool(starts)
            and bool(stops)
            and observed_trace == trace_id
            and str(stops[-1].get("trace") or "") == trace_id
            and start_kv.get("service") == "tun-cake"
            and start_kv.get("chain_id") == CHAIN_ID
            and stop_kv.get("service") == "tun-cake"
        )
        gaps: list[str] = []
        if trace_status == 404:
            gaps.append("no-trace-tail")
        ok = (
            version_ok
            and config_ok
            and run_rc == 0
            and health_ok
            and metrics_prom
            and status_ok
            and http_version_ok
            and trace_status == 404
            and trace_ok
        )
        health_detail = str(health_payload.get("status") or "-") if isinstance(health_payload, dict) else "-"
        detail = (
            f"cli_version={version_line if version_ok else '-'}; "
            f"config={'ok' if config_ok else 'fail'}; "
            f"healthz={health_status}(status={health_detail}); "
            f"metrics={metrics_status}(prom={'yes' if metrics_prom else 'no'}); "
            f"status={status_status}; http_version={http_version_status}; "
            f"trace_tail={trace_status}; trace_events={len(trace_events)}; "
            f"trace={observed_trace or '-'}(match={'yes' if trace_ok else 'no'}); "
            f"run_rc={run_rc}; contract_gap={'/'.join(gaps) or '-'}"
        )
        if not ok:
            detail += f"; log={_probe_log_tail(log_path)}"
        return Check(section, title, ok, detail)
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}; log={_probe_log_tail(log_path)}"
        return Check(section, title, False, detail)
    finally:
        _terminate(proc)


def _run_agent_runtime_probe(binary: str, *, tmp: Path) -> Check:
    section = "真实服务探针"
    title = "真实 agent-runtime 边界探针校验 version/doctor、I2 标准端点、Bearer 认证与 tracekit 生命周期"
    probe_dir = tmp / "agent-runtime-probe"
    data_dir = probe_dir / "data"
    workspace_root = probe_dir / "workspace"
    trace_dir = probe_dir / "trace"
    trace_dir.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    config_path = probe_dir / "config.json"
    log_path = probe_dir / "agent-runtime.log"
    config_path.write_text(
        json.dumps(
            {
                "listen": f"127.0.0.1:{port}",
                "data_dir": str(data_dir),
                "workspace_root": str(workspace_root),
                "provider": {"base_url": ""},
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    for key in (
        "AGENT_TRACE",
        "PLTN_TRACE",
        "PLTN_AGENT_TRACE",
        "PLTN_AGENT_RUNTIME_TRACE",
        "AGENT_TRACE_DIR",
        "PLTN_TRACE_DIR",
        "PLTN_TRACE_PATH",
        "PLTN_AGENT_TRACE_DIR",
        "PLTN_AGENT_RUNTIME_TRACE_DIR",
        "AGENT_TRACE_LEVEL",
        "PLTN_TRACE_LEVEL",
        "AGENT_TRACE_CAPACITY",
        "PLTN_TRACE_CAPACITY",
    ):
        env.pop(key, None)
    env["PLTN_TRACE"] = "on"
    env["PLTN_TRACE_DIR"] = str(trace_dir)
    version_rc, version_out, _ = _run_cli([binary, "version"], cwd=probe_dir, env=env)
    version_line = (version_out.strip().splitlines() or [""])[0]
    version_ok = version_rc == 0 and bool(version_line)
    doctor_rc, doctor_out, _ = _run_cli(
        [binary, "doctor", "--config", str(config_path)], cwd=probe_dir, env=env
    )
    doctor_ok = doctor_rc == 0 and "doctor: all required checks passed" in doctor_out
    base = f"http://127.0.0.1:{port}"
    proc: subprocess.Popen[str] | None = None
    try:
        with log_path.open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(
                [binary, "serve", "--config", str(config_path)],
                cwd=probe_dir,
                env=env,
                text=True,
                stdout=log,
                stderr=log,
            )
            _wait_until(
                lambda: _http_request(f"{base}/healthz", timeout=1.0)[0] == 200,
                timeout=20.0,
                interval=0.01,
                description="agent-runtime serve 启动健康检查",
            )
        token_path = data_dir / "api-token"
        token = token_path.read_text(encoding="utf-8").strip() if token_path.is_file() else ""
        token_mode = oct(token_path.stat().st_mode & 0o777) if token_path.is_file() else "-"
        token_ok = len(token) >= 32 and (os.name != "posix" or token_mode == "0o600")
        auth = {"Authorization": f"Bearer {token}"}
        health_status, health_body = _http_request(f"{base}/healthz", timeout=2.0)
        health_payload = _json(health_body)
        version_status, version_body = _http_request(f"{base}/version", timeout=2.0)
        version_payload = _json(version_body)
        metrics_status, metrics_body = _http_request(f"{base}/metrics", timeout=2.0)
        metrics_json_status, metrics_json_body = _http_request(f"{base}/metrics?format=json", timeout=2.0)
        metrics_json_payload = _json(metrics_json_body)
        no_auth_status, no_auth_body = _http_request(f"{base}/v1/healthz", timeout=2.0)
        no_auth_payload = _json(no_auth_body)
        auth_status, auth_body = _http_request(f"{base}/v1/healthz", headers=auth, timeout=2.0)
        auth_payload = _json(auth_body)
        v1_version_status, v1_version_body = _http_request(f"{base}/v1/version", headers=auth, timeout=2.0)
        v1_version_payload = _json(v1_version_body)
        trace_status, trace_body = _http_request(f"{base}/api/trace/tail?lines=200", timeout=3.0)
        tail_events = _parse_trace_lines(trace_body)
        tail_starts = [
            event
            for event in tail_events
            if event.get("event") == "process.start"
            and isinstance(event.get("kv"), dict)
            and event["kv"].get("command") == "serve"
        ]
        tail_trace = str(tail_starts[0].get("trace") or "") if tail_starts else ""
        api_traced = any(
            event.get("event") == "api.request"
            and event.get("trace") == tail_trace
            and isinstance(event.get("kv"), dict)
            and event["kv"].get("path") == "/v1/healthz"
            for event in tail_events
        )
        _terminate(proc)
        run_rc = proc.returncode if proc is not None and proc.returncode is not None else 127
        trace_events: list[dict[str, Any]] = []
        for segment in sorted(trace_dir.glob("*.ndjson")):
            try:
                trace_events.extend(_parse_trace_lines(segment.read_text(encoding="utf-8")))
            except OSError:
                continue
        serve_events = [
            event
            for event in trace_events
            if isinstance(event.get("kv"), dict) and event["kv"].get("command") == "serve"
        ]
        starts = [event for event in serve_events if event.get("event") == "process.start"]
        stops = [event for event in serve_events if event.get("event") == "process.stop"]
        trace_ok = (
            bool(tail_trace)
            and bool(starts)
            and bool(stops)
            and str(starts[0].get("trace") or "") == tail_trace
            and str(stops[-1].get("trace") or "") == tail_trace
            and api_traced
        )
        health_ok = (
            health_status == 200
            and isinstance(health_payload, dict)
            and health_payload.get("ok") is True
            and health_payload.get("status") == "ok"
            and health_payload.get("version") == version_line
        )
        version_http_ok = (
            version_status == 200
            and isinstance(version_payload, dict)
            and version_payload.get("version") == version_line
        )
        metrics_prom = (
            metrics_status == 200
            and "# TYPE " in metrics_body
            and "agent_runtime_api_requests_total" in metrics_body
        )
        metrics_json_ok = (
            metrics_json_status == 200
            and isinstance(metrics_json_payload, dict)
            and metrics_json_payload.get("ok") is True
            and metrics_json_payload.get("status") == "ok"
            and isinstance(metrics_json_payload.get("requests_total"), int)
            and metrics_json_payload.get("requests_total", 0) >= 1
        )
        no_auth_ok = (
            no_auth_status == 401
            and isinstance(no_auth_payload, dict)
            and (no_auth_payload.get("error") or {}).get("code") == "unauthorized"
        )
        auth_ok = auth_status == 200 and isinstance(auth_payload, dict) and auth_payload.get("status") == "ok"
        v1_version_ok = (
            v1_version_status == 200
            and isinstance(v1_version_payload, dict)
            and v1_version_payload.get("version") == version_line
            and isinstance(v1_version_payload.get("schema_version"), int)
        )
        gaps: list[str] = []
        if health_status == 404:
            gaps.append("no-healthz")
        if version_status == 404:
            gaps.append("no-version")
        if metrics_status == 404:
            gaps.append("no-metrics")
        if trace_status == 404:
            gaps.append("no-trace-tail")
        ok = (
            version_ok
            and doctor_ok
            and run_rc == 0
            and token_ok
            and health_ok
            and version_http_ok
            and metrics_prom
            and metrics_json_ok
            and no_auth_ok
            and auth_ok
            and v1_version_ok
            and trace_status == 200
            and trace_ok
        )
        detail = (
            f"version={version_line if version_ok else '-'}; "
            f"doctor={'ok' if doctor_ok else 'fail'}; "
            f"token={token_mode if token_ok else 'fail'}; "
            f"healthz={health_status}; version_http={version_status}; "
            f"metrics={metrics_status}(prom={'yes' if metrics_prom else 'no'}); "
            f"metrics_json={metrics_json_status}; v1_noauth={no_auth_status}; "
            f"v1_auth={auth_status}; v1_version={v1_version_status}; "
            f"trace_tail={trace_status}(events={len(tail_events)},api={'yes' if api_traced else 'no'}); "
            f"trace_events={len(trace_events)}; "
            f"trace={tail_trace or '-'}(match={'yes' if trace_ok else 'no'}); "
            f"run_rc={run_rc}; contract_gap={'/'.join(gaps) or 'none'}"
        )
        if not ok:
            detail += f"; log={_probe_log_tail(log_path)}"
        return Check(section, title, ok, detail)
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}; log={_probe_log_tail(log_path)}"
        return Check(section, title, False, detail)
    finally:
        _terminate(proc)


def _run_agent_fleet_probe(binary: str, *, tmp: Path) -> Check:
    section = "真实服务探针"
    title = (
        "真实 agent-fleet 边界探针校验 version/doctor/coord、Bearer 认证与 Prometheus 指标 "
        "并记录 I2 标准接口差异"
    )
    probe_dir = tmp / "agent-fleet-probe"
    data_dir = probe_dir / "data"
    token_path = data_dir / "api-token"
    probe_dir.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    config_path = probe_dir / "config.json"
    log_path = probe_dir / "agent-fleet.log"
    config_path.write_text(
        json.dumps(
            {
                "coordinator_id": "p91-boundary-probe",
                "listen": f"127.0.0.1:{port}",
                "data_dir": str(data_dir),
                "api_token_file": str(token_path),
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    version_rc, version_out, _ = _run_cli([binary, "version"], cwd=probe_dir, env=env)
    version_line = (version_out.strip().splitlines() or [""])[0]
    version_ok = version_rc == 0 and version_line.startswith("agent-fleet ")
    doctor_rc, doctor_out, _ = _run_cli(
        [binary, "doctor", "--config", str(config_path)], cwd=probe_dir, env=env
    )
    doctor_ok = doctor_rc == 0 and "config: ok" in doctor_out and "doctor: ok" in doctor_out
    base = f"http://127.0.0.1:{port}"
    proc: subprocess.Popen[str] | None = None
    try:
        with log_path.open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(
                [binary, "coord", "--config", str(config_path)],
                cwd=probe_dir,
                env=env,
                text=True,
                stdout=log,
                stderr=log,
            )
            _wait_until(
                lambda: _http_request(f"{base}/v1/healthz", timeout=1.0)[0] == 200,
                timeout=20.0,
                interval=0.01,
                description="agent-fleet coord 启动健康检查",
            )
        token = token_path.read_text(encoding="utf-8").strip() if token_path.is_file() else ""
        token_mode = oct(token_path.stat().st_mode & 0o777) if token_path.is_file() else "-"
        token_ok = len(token) >= 32 and (os.name != "posix" or token_mode == "0o600")
        auth = {"Authorization": f"Bearer {token}"}
        health_status, health_body = _http_request(f"{base}/v1/healthz", timeout=2.0)
        health_payload = _json(health_body)
        http_version_status, http_version_body = _http_request(f"{base}/v1/version", timeout=2.0)
        http_version_payload = _json(http_version_body)
        http_version = (
            str(http_version_payload.get("version") or "") if isinstance(http_version_payload, dict) else ""
        )
        nodes_noauth_status, nodes_noauth_body = _http_request(f"{base}/v1/nodes", timeout=2.0)
        nodes_noauth_payload = _json(nodes_noauth_body)
        nodes_status, nodes_body = _http_request(f"{base}/v1/nodes", headers=auth, timeout=2.0)
        nodes_payload = _json(nodes_body)
        metrics_noauth_status, _ = _http_request(f"{base}/v1/metrics", timeout=2.0)
        metrics_status, metrics_body = _http_request(f"{base}/v1/metrics", headers=auth, timeout=2.0)
        top_health_status, _ = _http_request(f"{base}/healthz", headers=auth, timeout=2.0)
        top_version_status, _ = _http_request(f"{base}/version", headers=auth, timeout=2.0)
        top_metrics_status, _ = _http_request(f"{base}/metrics", headers=auth, timeout=2.0)
        trace_status, _ = _http_request(f"{base}/api/trace/tail", headers=auth, timeout=2.0)
        _terminate(proc)
        run_rc = proc.returncode if proc is not None and proc.returncode is not None else 127
        health_ok = (
            health_status == 200
            and isinstance(health_payload, dict)
            and health_payload.get("status") == "ok"
            and isinstance(health_payload.get("nodes"), dict)
            and isinstance(health_payload.get("queue"), dict)
            and health_payload["queue"].get("queued") == 0
        )
        version_http_ok = (
            http_version_status == 200
            and isinstance(http_version_payload, dict)
            and bool(http_version)
            and http_version in version_line
        )
        nodes_noauth_ok = (
            nodes_noauth_status == 401
            and isinstance(nodes_noauth_payload, dict)
            and (nodes_noauth_payload.get("error") or {}).get("code") == "unauthorized"
        )
        nodes_ok = (
            nodes_status == 200
            and isinstance(nodes_payload, dict)
            and isinstance(nodes_payload.get("nodes"), list)
        )
        metrics_prom = metrics_status == 200 and "fleet_" in metrics_body
        gaps: list[str] = []
        if top_health_status == 404:
            gaps.append("v1-prefix")
        if metrics_noauth_status == 401:
            gaps.append("metrics-auth")
        if trace_status == 404:
            gaps.append("no-trace-tail")
        ok = (
            version_ok
            and doctor_ok
            and run_rc == 0
            and token_ok
            and health_ok
            and version_http_ok
            and nodes_noauth_ok
            and nodes_ok
            and metrics_noauth_status == 401
            and metrics_prom
            and top_health_status == 404
            and top_version_status == 404
            and top_metrics_status == 404
            and trace_status == 404
        )
        detail = (
            f"version={version_line if version_ok else '-'}; "
            f"doctor={'ok' if doctor_ok else 'fail'}; "
            f"token={token_mode if token_ok else 'fail'}; "
            f"healthz={health_status}; version_http={http_version_status}; "
            f"nodes_noauth={nodes_noauth_status}; nodes_auth={nodes_status}; "
            f"metrics={metrics_status}(prom={'yes' if metrics_prom else 'no'}); "
            f"metrics_noauth={metrics_noauth_status}; top_healthz={top_health_status}; "
            f"top_version={top_version_status}; top_metrics={top_metrics_status}; "
            f"trace_tail={trace_status}; trace=none; run_rc={run_rc}; "
            f"contract_gap={'/'.join(gaps) or '-'}"
        )
        if not ok:
            detail += f"; log={_probe_log_tail(log_path)}"
        return Check(section, title, ok, detail)
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}; log={_probe_log_tail(log_path)}"
        return Check(section, title, False, detail)
    finally:
        _terminate(proc)


def _run_tracekit_probe(
    binary: str,
    *,
    tmp: Path,
    doubles: dict[str, HopDouble],
    platoon_trace_text: str,
    trace_id: str,
    repaired_trace_id: str,
    redispatch_trace_id: str,
    fault_hop: str,
    work_package: str,
    task_id: str,
) -> tuple[Check, dict[str, Any]]:
    section = "真实服务探针"
    title = "真实 tracekit CLI 闭环探针校验 stats/query/tail 可回溯八跳、故障注入与重派 trace"
    probe_dir = tmp / "tracekit-probe"
    corpus = probe_dir / "segments"
    corpus.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    evidence: dict[str, Any] = {
        "ok": False,
        "fault_hop": fault_hop,
        "trace_id": trace_id,
        "repaired_trace_id": repaired_trace_id,
        "redispatch_trace_id": redispatch_trace_id,
        "version": "",
        "version_ok": False,
        "stats_ok": False,
        "stats_segments": 0,
        "stats_events": 0,
        "stats_event_names_ok": False,
        "trace_stats_ok": False,
        "trace_stats_events": 0,
        "trace_stats_start_events": 0,
        "trace_stats_end_events": 0,
        "repaired_query_ok": False,
        "repaired_query_events": 0,
        "repaired_query_start_events": 0,
        "repaired_query_end_events": 0,
        "repaired_query_hop_coverage": 0,
        "main_query_ok": False,
        "main_query_events": 0,
        "main_query_start_events": 0,
        "main_query_end_events": 0,
        "main_query_failed_events": 0,
        "fault_query_ok": False,
        "fault_query_events": 0,
        "netlink_redispatch_query_ok": False,
        "netlink_redispatch_query_events": 0,
        "platoon_redispatch_query_ok": False,
        "platoon_redispatch_query_events": 0,
        "trace_separation_ok": False,
        "tail_ok": False,
        "tail_events": 0,
        "contract_gap": "probe-failed",
        "error": "",
    }

    def _write_segment(path: Path, text: str) -> None:
        if text and not text.endswith("\n"):
            text += "\n"
        path.write_text(text, encoding="utf-8")

    _write_segment(corpus / "00-platoon.ndjson", platoon_trace_text)
    for index, (name, _) in enumerate(HOPS, start=1):
        _write_segment(
            corpus / f"{index:02d}-{name}.ndjson",
            doubles[name].state.trace_text(),
        )

    def _run(*args: str) -> tuple[int, str, str]:
        return _run_cli([binary, *args], cwd=probe_dir, env=env, timeout=20.0)

    try:
        version_rc, version_out, version_err = _run("version")
        version_line = (version_out.strip().splitlines() or [""])[0]
        version_ok = version_rc == 0 and version_line.startswith("tracekit ")

        stats_rc, stats_out, stats_err = _run("stats", "--dir", str(corpus), "--top", "0", "--json")
        stats_payload = _json(stats_out)
        stats_segments = stats_payload.get("segments") if isinstance(stats_payload, dict) else None
        stats_events = stats_payload.get("events") if isinstance(stats_payload, dict) else None
        stats_by_name = (
            stats_payload.get("events_by_name")
            if isinstance(stats_payload, dict) and isinstance(stats_payload.get("events_by_name"), dict)
            else {}
        )
        required_events = (
            "netlink.hop.start",
            "netlink.hop.end",
            "audit.chain",
            "audit.fault",
            "netlink.redispatch",
            "platoon.redispatch",
        )
        stats_event_names_ok = all(int(stats_by_name.get(name, 0) or 0) > 0 for name in required_events)
        stats_ok = (
            stats_rc == 0
            and isinstance(stats_payload, dict)
            and stats_segments == len(HOPS) + 1
            and isinstance(stats_events, int)
            and stats_events > 0
            and stats_event_names_ok
        )

        ts_rc, ts_out, ts_err = _run(
            "stats",
            "--dir",
            str(corpus),
            "--trace",
            repaired_trace_id,
            "--top",
            "0",
            "--json",
        )
        ts_payload = _json(ts_out)
        ts_events = ts_payload.get("events") if isinstance(ts_payload, dict) else None
        ts_by_name = (
            ts_payload.get("events_by_name")
            if isinstance(ts_payload, dict) and isinstance(ts_payload.get("events_by_name"), dict)
            else {}
        )
        ts_starts = int(ts_by_name.get("netlink.hop.start", 0) or 0)
        ts_ends = int(ts_by_name.get("netlink.hop.end", 0) or 0)
        trace_stats_ok = (
            ts_rc == 0
            and isinstance(ts_events, int)
            and ts_events >= len(HOPS) * 2
            and ts_starts == len(HOPS)
            and ts_ends == len(HOPS)
        )

        query_rc, query_out, query_err = _run(
            "query",
            "--dir",
            str(corpus),
            "--trace",
            repaired_trace_id,
            "--event",
            "netlink.hop.*",
            "--format",
            "jsonl",
        )
        hop_events = _parse_trace_lines(query_out)
        hop_names: set[str] = set()
        hop_starts = 0
        hop_ends = 0
        hop_query_ok = query_rc == 0 and len(hop_events) == len(HOPS) * 2
        for event in hop_events:
            kv = event.get("kv") if isinstance(event.get("kv"), dict) else {}
            hop = str(kv.get("hop") or "")
            if not _same_trace_id(event.get("trace"), repaired_trace_id):
                hop_query_ok = False
            if hop not in HOP_NAMES or kv.get("chain_id") != CHAIN_ID:
                hop_query_ok = False
            else:
                hop_names.add(hop)
            if event.get("event") == "netlink.hop.start":
                hop_starts += 1
            elif event.get("event") == "netlink.hop.end":
                hop_ends += 1
            else:
                hop_query_ok = False
        hop_query_ok = (
            hop_query_ok and len(hop_names) == len(HOPS) and hop_starts == len(HOPS) and hop_ends == len(HOPS)
        )

        main_rc, main_out, main_err = _run(
            "query",
            "--dir",
            str(corpus),
            "--trace",
            trace_id,
            "--event",
            "netlink.hop.*",
            "--format",
            "jsonl",
        )
        main_hop_events = _parse_trace_lines(main_out)
        main_counts = {name: {"start": 0, "end": 0, "failed": 0} for name in HOP_NAMES}
        fault_index = HOP_NAMES.index(fault_hop)
        main_query_ok = main_rc == 0 and len(main_hop_events) == 17 + 2 * fault_index
        main_failed_count = 0
        for event in main_hop_events:
            kv = event.get("kv") if isinstance(event.get("kv"), dict) else {}
            hop = str(kv.get("hop") or "")
            name = str(event.get("event") or "")
            if not _same_trace_id(event.get("trace"), trace_id):
                main_query_ok = False
            if hop not in main_counts or kv.get("chain_id") != CHAIN_ID:
                main_query_ok = False
                continue
            if name == "netlink.hop.start":
                main_counts[hop]["start"] += 1
            elif name == "netlink.hop.end":
                main_counts[hop]["end"] += 1
            elif name == "netlink.hop.failed":
                main_counts[hop]["failed"] += 1
                main_failed_count += 1
                if hop != fault_hop or str(kv.get("status")) != "503":
                    main_query_ok = False
            else:
                main_query_ok = False
        for index, name in enumerate(HOP_NAMES):
            if index < fault_index:
                expected_main = (2, 2, 0)
            elif index == fault_index:
                expected_main = (1, 1, 1)
            else:
                expected_main = (1, 1, 0)
            counts = main_counts[name]
            if (counts["start"], counts["end"], counts["failed"]) != expected_main:
                main_query_ok = False
        main_start_count = sum(item["start"] for item in main_counts.values())
        main_end_count = sum(item["end"] for item in main_counts.values())
        main_query_ok = (
            main_query_ok
            and main_failed_count == 1
            and main_start_count == len(HOPS) + fault_index
            and main_end_count == len(HOPS) + fault_index
        )

        def _query_event(
            name: str,
            *,
            trace: str,
        ) -> tuple[int, list[dict[str, Any]]]:
            rc, out, _ = _run(
                "query",
                "--dir",
                str(corpus),
                "--trace",
                trace,
                "--event",
                name,
                "--format",
                "jsonl",
            )
            return rc, _parse_trace_lines(out)

        fault_rc, fault_events = _query_event("audit.fault", trace=trace_id)
        fault_matches = [
            event
            for event in fault_events
            if _same_trace_id(event.get("trace"), trace_id)
            and isinstance(event.get("kv"), dict)
            and event["kv"].get("chain_id") == CHAIN_ID
            and event["kv"].get("fault_hop") == fault_hop
        ]
        fault_ok = fault_rc == 0 and len(fault_events) == 1 and len(fault_matches) == 1

        redispatch_rc, redispatch_events = _query_event("netlink.redispatch", trace=trace_id)
        redispatch_matches = [
            event
            for event in redispatch_events
            if _same_trace_id(event.get("trace"), trace_id)
            and isinstance(event.get("kv"), dict)
            and event["kv"].get("chain_id") == CHAIN_ID
            and event["kv"].get("fault_hop") == fault_hop
            and event["kv"].get("task") == task_id
        ]
        redispatch_ok = redispatch_rc == 0 and len(redispatch_events) == 1 and len(redispatch_matches) == 1

        if redispatch_trace_id:
            platoon_rc, platoon_events = _query_event(
                "platoon.redispatch",
                trace=redispatch_trace_id,
            )
        else:
            platoon_rc, platoon_events = 1, []
        platoon_matches = [
            event
            for event in platoon_events
            if _same_trace_id(event.get("trace"), redispatch_trace_id)
            and isinstance(event.get("kv"), dict)
            and event["kv"].get("work_package") == work_package
            and event["kv"].get("task") == task_id
        ]
        platoon_query_ok = platoon_rc == 0 and len(platoon_events) == 1 and len(platoon_matches) == 1
        trace_separation_ok = (
            bool(trace_id)
            and bool(repaired_trace_id)
            and bool(redispatch_trace_id)
            and not _same_trace_id(trace_id, repaired_trace_id)
            and not _same_trace_id(trace_id, redispatch_trace_id)
            and not _same_trace_id(repaired_trace_id, redispatch_trace_id)
        )

        tail_rc, tail_out, tail_err = _run(
            "tail",
            "--dir",
            str(corpus),
            "--trace",
            repaired_trace_id,
            "-n",
            "3",
            "-follow=false",
            "--json",
        )
        tail_events = _parse_trace_lines(tail_out)
        tail_ok = (
            tail_rc == 0
            and len(tail_events) == 3
            and all(
                _same_trace_id(event.get("trace"), repaired_trace_id) and bool(event.get("event"))
                for event in tail_events
            )
        )
        ok = (
            version_ok
            and stats_ok
            and trace_stats_ok
            and hop_query_ok
            and main_query_ok
            and fault_ok
            and redispatch_ok
            and platoon_query_ok
            and trace_separation_ok
            and tail_ok
        )
        contract_gap = "none" if ok else "probe-failed"
        evidence.update(
            {
                "ok": ok,
                "version": version_line if version_ok else "",
                "version_ok": version_ok,
                "stats_ok": stats_ok,
                "stats_segments": int(stats_segments or 0),
                "stats_events": int(stats_events or 0),
                "stats_event_names_ok": stats_event_names_ok,
                "trace_stats_ok": trace_stats_ok,
                "trace_stats_events": int(ts_events or 0),
                "trace_stats_start_events": ts_starts,
                "trace_stats_end_events": ts_ends,
                "repaired_query_ok": hop_query_ok,
                "repaired_query_events": len(hop_events),
                "repaired_query_start_events": hop_starts,
                "repaired_query_end_events": hop_ends,
                "repaired_query_hop_coverage": len(hop_names),
                "main_query_ok": main_query_ok,
                "main_query_events": len(main_hop_events),
                "main_query_start_events": main_start_count,
                "main_query_end_events": main_end_count,
                "main_query_failed_events": main_failed_count,
                "fault_query_ok": fault_ok,
                "fault_query_events": len(fault_events),
                "netlink_redispatch_query_ok": redispatch_ok,
                "netlink_redispatch_query_events": len(redispatch_events),
                "platoon_redispatch_query_ok": platoon_query_ok,
                "platoon_redispatch_query_events": len(platoon_events),
                "trace_separation_ok": trace_separation_ok,
                "tail_ok": tail_ok,
                "tail_events": len(tail_events),
                "contract_gap": contract_gap,
            }
        )
        detail = (
            f"version={version_line if version_ok else '-'}; "
            f"stats=segments={stats_segments if stats_segments is not None else '-'},"
            f"events={stats_events if stats_events is not None else '-'}; "
            f"trace_stats=events={ts_events if ts_events is not None else '-'},"
            f"hops={ts_starts}/{len(HOPS)}; "
            f"query_hops={len(hop_events)}; "
            f"query_hop_coverage={len(hop_names)}/{len(HOPS)}; "
            f"main_hops={len(main_hop_events)}; "
            f"main_failed={main_failed_count}; "
            f"query_fault={len(fault_matches)}; "
            f"query_netlink={len(redispatch_matches)}; "
            f"query_platoon={len(platoon_matches)}; "
            f"main_fault={len(fault_matches)}; "
            f"main_netlink={len(redispatch_matches)}; "
            f"redispatch_trace={redispatch_trace_id or '-'}; "
            f"trace_separation={'yes' if trace_separation_ok else 'no'}; "
            f"tail={len(tail_events)}; trace={repaired_trace_id}; contract_gap={contract_gap}"
        )
        if not ok:
            stderr_tail = " | ".join(
                text.strip().splitlines()[-1]
                for text in (version_err, stats_err, ts_err, query_err, main_err, tail_err)
                if text.strip()
            )[:300]
            detail += (
                f"; rc=version:{version_rc},stats:{stats_rc},trace_stats:{ts_rc},"
                f"query:{query_rc},main:{main_rc},fault:{fault_rc},redispatch:{redispatch_rc},"
                f"platoon:{platoon_rc},tail:{tail_rc}"
            )
            if stderr_tail:
                detail += f"; stderr={stderr_tail}"
        return Check(section, title, ok, detail), evidence
    except Exception as exc:
        evidence["error"] = f"{type(exc).__name__}: {exc}"
        return Check(section, title, False, evidence["error"]), evidence


def _git(*args: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
    except OSError:
        return "unknown"
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def _collect(
    tmp: Path,
    *,
    fault_hop: str,
    tun_cake_binary: str | None,
    certwarden_binary: str | None,
    cake_control_binary: str | None,
    fwdstack_binary: str | None,
    tun_cake_probe_binary: str | None,
    agent_runtime_binary: str | None,
    agent_fleet_binary: str | None,
    tracekit_binary: str | None,
) -> tuple[list[Check], dict[str, dict[str, str]], dict[str, Any]]:
    checks: list[Check] = []
    trace_id = f"0x{time.time_ns():016x}"
    platoon_port = _free_port()

    spec_path = tmp / "org.yaml"
    script_path = tmp / "turns.yaml"
    spec_path.write_text(ORG_SPEC, encoding="utf-8")
    script_path.write_text(ORG_SCRIPT, encoding="utf-8")

    doubles: dict[str, HopDouble] = {}
    for name, role in HOPS:
        doubles[name] = HopDouble(
            name=name,
            role=role,
            port=_free_port(),
            trace_id=trace_id,
            tmp=tmp,
        )
    registry_path = tmp / "i5-registry.json"

    components: dict[str, dict[str, str]] = {
        "platoon": {
            "mode": "python_subprocess",
            "detail": "python -m platoon serve (real HTTP + trace)",
        }
    }
    for name, _ in HOPS:
        components[name] = {"mode": doubles[name].mode, "detail": doubles[name].detail}
    if tun_cake_binary:
        components["tun-cake-netlink-check"] = {
            "mode": "real_binary",
            "detail": f"{tun_cake_binary} netlink check -json",
        }
    if certwarden_binary:
        components["certwarden-probe"] = {
            "mode": "real_binary",
            "detail": f"{certwarden_binary} serve --config <isolated-temp>/server.yaml",
        }
    if cake_control_binary:
        components["cake-control-probe"] = {
            "mode": "real_binary",
            "detail": f"{cake_control_binary} -config <isolated-temp>/config.yaml",
        }
    if fwdstack_binary:
        components["fwdstack-probe"] = {
            "mode": "real_binary",
            "detail": (
                f"{fwdstack_binary} "
                "-version/-platform-info/-check-config/-run-for <isolated-temp>/fwdstack.yaml"
            ),
        }
    if tun_cake_probe_binary:
        components["tun-cake-probe"] = {
            "mode": "real_binary",
            "detail": (
                f"{tun_cake_probe_binary} -run -tun <ephemeral-tun> "
                "-metrics-listen 127.0.0.1:<free-port> -socket '' "
                "-trace-dir <isolated-temp>/trace"
            ),
        }
    if agent_runtime_binary:
        components["agent-runtime-probe"] = {
            "mode": "real_binary",
            "detail": f"{agent_runtime_binary} version/doctor/serve --config <isolated-temp>/config.json",
        }
    if agent_fleet_binary:
        components["agent-fleet-probe"] = {
            "mode": "real_binary",
            "detail": f"{agent_fleet_binary} version/doctor/coord --config <isolated-temp>/config.json",
        }
    if tracekit_binary:
        components["tracekit-probe"] = {
            "mode": "real_binary",
            "detail": (
                f"{tracekit_binary} version/stats/query/tail --dir <isolated-temp>/tracekit-probe/segments"
            ),
        }

    extra: dict[str, Any] = {
        "chain_id": CHAIN_ID,
        "fault_hop": fault_hop,
        "trace_id": trace_id,
        "tun_cake_check": "real_binary" if tun_cake_binary else "not_run",
        "certwarden_probe": "real_binary" if certwarden_binary else "not_run",
        "cake_control_probe": "real_binary" if cake_control_binary else "not_run",
        "fwdstack_probe": "real_binary" if fwdstack_binary else "not_run",
        "tun_cake_probe": "real_binary" if tun_cake_probe_binary else "not_run",
        "agent_runtime_probe": "real_binary" if agent_runtime_binary else "not_run",
        "agent_fleet_probe": "real_binary" if agent_fleet_binary else "not_run",
        "tracekit_probe": "real_binary" if tracekit_binary else "not_run",
    }

    platoon = PlatoonServer(
        port=platoon_port,
        tmp=tmp,
        spec_path=spec_path,
        script_path=script_path,
        log_path=tmp / "platoon.log",
    )
    tracekit_evidence: dict[str, Any] = {}

    try:
        platoon.start()
        for double in doubles.values():
            double.start()
        _write_registry(registry_path, trace_id=trace_id, doubles=doubles)
        _wait_until(
            lambda: all(
                _http_request(f"{double.base_url}/healthz", timeout=5.0)[0] == 200
                for double in doubles.values()
            ),
            timeout=30.0,
            interval=0.01,
            description="八跳合同替身健康检查",
        )
        checks.append(
            Check(
                "准备",
                "真实 platoon 与八个 I5 合同替身启动并完成健康基线",
                _platoon_identity_ok(platoon.base_url),
                f"registry={registry_path.name}; hops=8/8; platoon=python_subprocess; "
                f"url={platoon.base_url}; "
                f"identity={'platoon' if _platoon_identity_ok(platoon.base_url) else 'mismatch'}; "
                "eight_services=contract_double",
            )
        )

        ok, completed, failed_hop, artifacts, error = _run_chain(CHAIN_ID, trace_id, doubles)
        chain_ok = ok and len(completed) == len(HOPS) and all(artifacts.get(name) for name, _ in HOPS)
        checks.append(
            Check(
                "链路执行",
                "八跳按顺序完成隧道、策略、整形、转发、证书、审计与分享",
                chain_ok,
                f"hops={len(completed)}/{len(HOPS)}; chain={CHAIN_ID}; "
                f"failed_hop={failed_hop or '-'}; tunnel={artifacts.get('quicktunnel', '-')}; "
                f"share={artifacts.get('gopaste', '-')}; error={error or '-'}",
            )
        )

        traced_hops: list[str] = []
        trace_events = 0
        for name, _ in HOPS:
            events = _tail_events(doubles[name])
            trace_events += len(events)
            matched = [
                event
                for event in events
                if event.get("trace") == trace_id
                and isinstance(event.get("kv"), dict)
                and event["kv"].get("chain_id") == CHAIN_ID
                and event["kv"].get("hop") == name
                and event.get("event") in {"netlink.hop.start", "netlink.hop.end"}
            ]
            if matched:
                traced_hops.append(name)
        checker_ok = True
        checker_detail = "not_run"
        if tun_cake_binary:
            checker_ok, checker_detail, _ = _run_tun_cake_check(
                tun_cake_binary,
                registry_path=registry_path,
                trace_id=trace_id,
            )
        checks.append(
            Check(
                "trace 串联",
                "八跳 tracekit 事件共享同一 trace id 与 chain id",
                len(traced_hops) == len(HOPS) and trace_events >= len(HOPS) * 2 and checker_ok,
                f"hops_with_trace={len(traced_hops)}/{len(HOPS)}; events={trace_events}; "
                f"trace={trace_id}; chain={CHAIN_ID}; "
                f"tun_cake_check={'PASS' if tun_cake_binary and checker_ok else checker_detail}",
            )
        )
        if tun_cake_binary:
            extra["tun_cake_check_detail"] = checker_detail

        doubles[fault_hop].state.set_fault(True)
        health_status, _ = _http_request(f"{doubles[fault_hop].base_url}/healthz", timeout=5.0)
        fault_ok, fault_completed, fault_failed, _, _ = _run_chain(CHAIN_ID, trace_id, doubles)
        expected_index = HOP_NAMES.index(fault_hop)
        audit_status, _ = _http_request(
            f"{doubles['logboat'].base_url}/i5/audit-fault",
            method="POST",
            payload={
                "chain_id": CHAIN_ID,
                "fault_hop": fault_hop,
                "fault": "step_503",
            },
            timeout=10.0,
        )
        logboat_events = _tail_events(doubles["logboat"])
        audit_fault = [
            event
            for event in logboat_events
            if event.get("event") == "audit.fault"
            and isinstance(event.get("kv"), dict)
            and event["kv"].get("chain_id") == CHAIN_ID
            and event["kv"].get("fault_hop") == fault_hop
        ]
        checks.append(
            Check(
                "故障注入",
                "指定跳返回 503，链路停在故障跳并写入 audit.fault",
                health_status == 503
                and not fault_ok
                and fault_failed == fault_hop
                and fault_completed == list(HOP_NAMES[:expected_index])
                and audit_status == 200
                and bool(audit_fault),
                f"fault_hop={fault_hop}; health={health_status}; completed={len(fault_completed)}; "
                f"failed_hop={fault_failed or '-'}; audit_fault_events={len(audit_fault)}",
            )
        )

        payload = {
            "work_package": f"i5:{fault_hop}",
            "reason": f"I5 chain fault at {fault_hop}",
            "service": fault_hop,
            "detail": f"chain={CHAIN_ID} trace={trace_id} hop={fault_hop}",
        }
        redispatch_status, redispatch_body = _http_request(
            f"{platoon.base_url}/api/redispatch",
            method="POST",
            payload=payload,
            timeout=15.0,
        )
        redispatch_payload = _json(redispatch_body)
        task_value = redispatch_payload.get("task") if isinstance(redispatch_payload, dict) else None
        if isinstance(task_value, dict):
            task_id = str(task_value.get("id") or task_value.get("task_id") or "")
        elif isinstance(task_value, str):
            task_id = task_value
        else:
            task_id = ""
        if not task_id and isinstance(redispatch_payload, dict):
            task_id = str(redispatch_payload.get("task_id") or "")
        checks.append(
            Check(
                "platoon 重派",
                "脚本调用真实 POST /api/redispatch 并收到 202",
                redispatch_status == 202
                and isinstance(redispatch_payload, dict)
                and redispatch_payload.get("ok") is True
                and bool(task_id),
                f"work_package={payload['work_package']}; status={redispatch_status}; task={task_id or '-'}",
            )
        )

        trace_status, trace_text = _http_request(f"{platoon.base_url}/api/trace/tail?lines=500", timeout=10.0)
        platoon_events = _parse_trace_lines(trace_text)
        redispatch_trace = [
            event
            for event in platoon_events
            if event.get("event") == "platoon.redispatch"
            and isinstance(event.get("kv"), dict)
            and event["kv"].get("work_package") == payload["work_package"]
        ]
        trace_event = redispatch_trace[-1] if redispatch_trace else {}
        platoon_trace_id = str(trace_event.get("trace") or "")
        traced_task_id = str((trace_event.get("kv") or {}).get("task") or "")
        note_status, _ = _http_request(
            f"{doubles['logboat'].base_url}/i5/redispatch",
            method="POST",
            payload={
                "chain_id": CHAIN_ID,
                "fault_hop": fault_hop,
                "result": "accepted",
                "task": task_id,
            },
            timeout=10.0,
        )
        logboat_after = _tail_events(doubles["logboat"])
        netlink_redispatch = [
            event
            for event in logboat_after
            if event.get("event") == "netlink.redispatch"
            and isinstance(event.get("kv"), dict)
            and event["kv"].get("chain_id") == CHAIN_ID
            and event["kv"].get("fault_hop") == fault_hop
        ]
        checks.append(
            Check(
                "trace 定位",
                "platoon trace 与 logboat netlink.redispatch 可按 chain id 串联",
                trace_status == 200
                and bool(platoon_trace_id)
                and bool(traced_task_id)
                and note_status == 200
                and bool(netlink_redispatch),
                f"platoon_http={trace_status}; event=platoon.redispatch; "
                f"trace={platoon_trace_id or '-'}; task={traced_task_id or '-'}; "
                f"netlink_redispatch={len(netlink_redispatch)}",
            )
        )

        def _terminal_task() -> dict[str, Any] | None:
            if not task_id:
                return None
            status, body = _http_request(f"{platoon.base_url}/tasks/{task_id}", timeout=10.0)
            if status != 200:
                return None
            snapshot = _json(body)
            if not isinstance(snapshot, dict):
                return None
            return snapshot if snapshot.get("state") in TERMINAL_STATES else None

        snapshot = _wait_until(
            _terminal_task,
            timeout=30.0,
            interval=0.01,
            description="I5 重派任务进入终态",
        )
        result = snapshot.get("result") if isinstance(snapshot.get("result"), dict) else {}
        checks.append(
            Check(
                "重派收口",
                "platoon 重派任务执行并交付 i5-netlink-repair",
                snapshot.get("state") == "succeeded" and result.get("artifact") == "i5-netlink-repair",
                f"task={task_id}; state={snapshot.get('state')}; artifact={result.get('artifact')}",
            )
        )

        doubles[fault_hop].state.set_fault(False)
        _wait_until(
            lambda: _http_request(f"{doubles[fault_hop].base_url}/healthz", timeout=5.0)[0] == 200,
            timeout=15.0,
            interval=0.01,
            description="故障跳恢复健康",
        )
        repaired_trace_id = f"0x{time.time_ns():016x}"
        for double in doubles.values():
            with double.state.lock:
                double.state.trace_id = repaired_trace_id
        repaired_ok, repaired_completed, repaired_failed, repaired_artifacts, repaired_error = _run_chain(
            CHAIN_ID, repaired_trace_id, doubles
        )
        metrics_status, metrics_body = _http_request(f"{platoon.base_url}/metrics", timeout=10.0)
        metrics_payload = _json(metrics_body)
        tasks_metrics: dict[str, Any] = {}
        metrics_ok = False
        if metrics_status == 200 and isinstance(metrics_payload, dict):
            tasks_metrics = metrics_payload.get("tasks", {})
            metrics_ok = (
                tasks_metrics.get("total") == 1
                and tasks_metrics.get("non_terminal") == 0
                and tasks_metrics.get("terminal", {}).get("succeeded") == 1
            )
        logboat_final = _tail_events(doubles["logboat"])
        redispatch_notes = [event for event in logboat_final if event.get("event") == "netlink.redispatch"]
        checks.append(
            Check(
                "修复重放",
                "故障解除后八跳重放成功且 platoon 只收口一次重派",
                repaired_ok
                and len(repaired_completed) == len(HOPS)
                and all(repaired_artifacts.get(name) for name, _ in HOPS)
                and metrics_ok
                and len(redispatch_notes) == 1,
                f"hops={len(repaired_completed)}/{len(HOPS)}; failed_hop={repaired_failed or '-'}; "
                f"tasks_total={tasks_metrics.get('total')}; "
                f"non_terminal={tasks_metrics.get('non_terminal')}; "
                f"succeeded={tasks_metrics.get('terminal', {}).get('succeeded')}; "
                f"redispatch_events={len(redispatch_notes)}; error={repaired_error or '-'}",
            )
        )

        healthy = sum(
            1
            for double in doubles.values()
            if _http_request(f"{double.base_url}/healthz", timeout=5.0)[0] == 200
        )
        platoon_final_status, platoon_final_trace = _http_request(
            f"{platoon.base_url}/api/trace/tail?lines=500", timeout=10.0
        )
        platoon_final_events = _parse_trace_lines(platoon_final_trace)
        total_platoon_redispatches = sum(
            1
            for event in platoon_final_events
            if event.get("event") == "platoon.redispatch"
            and isinstance(event.get("kv"), dict)
            and event["kv"].get("work_package") == payload["work_package"]
        )
        trace_boundary = _trace_boundary_evidence(
            doubles=doubles,
            trace_id=trace_id,
            repaired_trace_id=repaired_trace_id,
            redispatch_trace_id=platoon_trace_id,
            platoon_events=platoon_final_events,
            fault_hop=fault_hop,
            task_id=task_id,
            work_package=str(payload["work_package"]),
        )
        trace_contract = _trace_contract_evidence(
            doubles=doubles,
            trace_id=trace_id,
            repaired_trace_id=repaired_trace_id,
            redispatch_trace_id=platoon_trace_id,
            platoon_events=platoon_final_events,
            fault_hop=fault_hop,
            task_id=task_id,
            work_package=str(payload["work_package"]),
            reason=str(payload["reason"]),
            detail=str(payload["detail"]),
        )
        checks.append(
            Check(
                "全链收口",
                "八跳恢复全健康且重派 trace 仍可回溯，主/修复/重派 trace 边界隔离与事件契约一致",
                healthy == len(HOPS)
                and platoon_final_status == 200
                and total_platoon_redispatches == 1
                and trace_boundary["ok"]
                and trace_contract["ok"],
                f"healthy={healthy}/{len(HOPS)}; platoon_http={platoon_final_status}; "
                f"redispatch_trace_events={total_platoon_redispatches}; "
                f"logboat_events={len(logboat_final)}; "
                f"main_hops={trace_boundary['main_hop_events']}; "
                f"main_failed={trace_boundary['main_failed_events']}; "
                f"repaired_hops={trace_boundary['repaired_hop_events']}; "
                f"repaired_failed={trace_boundary['repaired_failed_events']}; "
                f"trace_separation={'yes' if trace_boundary['trace_separation'] else 'no'}; "
                f"trace_contract={'ok' if trace_contract['ok'] else 'fail'}; "
                f"main_events={trace_contract['main_events']}; "
                f"repaired_events={trace_contract['repaired_events']}; "
                f"schema_errors={trace_contract['schema_errors']}; "
                f"sequence_errors={trace_contract['sequence_errors']}; "
                f"event_count_errors={trace_contract['event_count_errors']}",
            )
        )
        if certwarden_binary:
            checks.append(_run_certwarden_probe(certwarden_binary, tmp=tmp))
        if cake_control_binary:
            checks.append(_run_cake_control_probe(cake_control_binary, tmp=tmp))
        if fwdstack_binary:
            checks.append(_run_fwdstack_probe(fwdstack_binary, tmp=tmp))
        if tun_cake_probe_binary:
            checks.append(_run_tun_cake_probe(tun_cake_probe_binary, tmp=tmp))
        if agent_runtime_binary:
            checks.append(_run_agent_runtime_probe(agent_runtime_binary, tmp=tmp))
        if agent_fleet_binary:
            checks.append(_run_agent_fleet_probe(agent_fleet_binary, tmp=tmp))
        if tracekit_binary:
            tracekit_check, tracekit_evidence = _run_tracekit_probe(
                tracekit_binary,
                tmp=tmp,
                doubles=doubles,
                platoon_trace_text=platoon_final_trace,
                trace_id=trace_id,
                repaired_trace_id=repaired_trace_id,
                redispatch_trace_id=platoon_trace_id,
                fault_hop=fault_hop,
                work_package=str(payload["work_package"]),
                task_id=task_id,
            )
            checks.append(tracekit_check)
        extra.update(
            {
                "task_id": task_id,
                "repaired_trace_id": repaired_trace_id,
                "artifacts": repaired_artifacts,
                "failed_hop": fault_failed,
                "fault_completed": len(fault_completed),
                "fault_health_status": health_status,
                "redispatch_trace_id": platoon_trace_id,
                "trace_boundary": trace_boundary,
                "trace_contract": trace_contract,
                "tracekit_evidence": tracekit_evidence,
            }
        )
    except Exception as exc:
        checks.append(
            Check(
                "排练失败",
                "I5 网络全家桶链路排练未完成",
                False,
                f"{type(exc).__name__}: {exc}",
            )
        )
    finally:
        for double in doubles.values():
            double.stop()
        platoon.stop()

    return checks, components, extra


def _sanitize(text: str, *, tmp_name: str) -> str:
    return text.replace(tmp_name, "<tmp>").replace(str(ROOT), ".")


def _escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _command_line() -> str:
    script = Path(sys.argv[0])
    shown = "scripts/i5_netlink_rehearsal.py" if script.resolve() == Path(__file__).resolve() else str(script)
    return shlex.join([Path(sys.executable).name, shown, *sys.argv[1:]])


def _trace_boundary_line(boundary: Any) -> str:
    if not isinstance(boundary, dict):
        return "- 故障 trace 边界：not_run"
    return (
        "- 故障 trace 边界："
        f"ok={'yes' if boundary.get('ok') else 'no'}；"
        f"main_hops={boundary.get('main_hop_events', 0)}；"
        f"main_failed={boundary.get('main_failed_events', 0)}；"
        f"main_audit_fault={boundary.get('main_audit_fault_events', 0)}；"
        f"main_netlink_redispatch={boundary.get('main_netlink_redispatch_events', 0)}；"
        f"repaired_hops={boundary.get('repaired_hop_events', 0)}；"
        f"repaired_failed={boundary.get('repaired_failed_events', 0)}；"
        f"repaired_audit_chain={boundary.get('repaired_audit_chain_events', 0)}；"
        f"redispatch_trace_events={boundary.get('redispatch_trace_events', 0)}；"
        f"trace_separation={'yes' if boundary.get('trace_separation') else 'no'}"
    )


def _trace_contract_line(contract: Any) -> str:
    if not isinstance(contract, dict):
        return "- 故障 trace 事件契约：not_run"
    return (
        "- 故障 trace 事件契约："
        f"ok={'yes' if contract.get('ok') else 'no'}；"
        f"main_events={contract.get('main_events', 0)}；"
        f"repaired_events={contract.get('repaired_events', 0)}；"
        f"main_hop_start={contract.get('main_hop_start_events', 0)}；"
        f"main_hop_end={contract.get('main_hop_end_events', 0)}；"
        f"main_hop_failed={contract.get('main_hop_failed_events', 0)}；"
        f"main_audit_chain={contract.get('main_audit_chain_events', 0)}；"
        f"main_fault_injected={contract.get('main_fault_injected_events', 0)}；"
        f"main_fault_repaired={contract.get('main_fault_repaired_events', 0)}；"
        f"repaired_audit_chain={contract.get('repaired_audit_chain_events', 0)}；"
        f"platoon_redispatch={contract.get('platoon_redispatch_events', 0)}；"
        f"schema_errors={contract.get('schema_errors', 0)}；"
        f"sequence_errors={contract.get('sequence_errors', 0)}；"
        f"event_count_errors={contract.get('event_count_errors', 0)}"
    )


def _tracekit_evidence_line(evidence: Any) -> str:
    if not isinstance(evidence, dict) or not evidence:
        return "- 真实 tracekit CLI 探针证据：not_run"
    return (
        "- 真实 tracekit CLI 探针证据："
        f"ok={'yes' if evidence.get('ok') else 'no'}；"
        f"version={evidence.get('version') or '-'}；"
        f"stats_ok={'yes' if evidence.get('stats_ok') else 'no'}；"
        f"stats_segments={evidence.get('stats_segments', 0)}；"
        f"stats_events={evidence.get('stats_events', 0)}；"
        f"stats_event_names={'yes' if evidence.get('stats_event_names_ok') else 'no'}；"
        f"trace_stats_events={evidence.get('trace_stats_events', 0)}；"
        f"trace_stats_hops={evidence.get('trace_stats_start_events', 0)}/"
        f"{evidence.get('trace_stats_end_events', 0)}；"
        f"repaired_query={evidence.get('repaired_query_events', 0)}；"
        f"repaired_hops={evidence.get('repaired_query_hop_coverage', 0)}/8；"
        f"main_query={evidence.get('main_query_events', 0)}；"
        f"main_start_end_failed={evidence.get('main_query_start_events', 0)}/"
        f"{evidence.get('main_query_end_events', 0)}/{evidence.get('main_query_failed_events', 0)}；"
        f"fault_query={evidence.get('fault_query_events', 0)}；"
        f"netlink_redispatch_query={evidence.get('netlink_redispatch_query_events', 0)}；"
        f"platoon_redispatch_query={evidence.get('platoon_redispatch_query_events', 0)}；"
        f"trace_separation={'yes' if evidence.get('trace_separation_ok') else 'no'}；"
        f"tail={evidence.get('tail_events', 0)}；"
        f"contract_gap={evidence.get('contract_gap', 'probe-failed')}"
    )


def _render(
    checks: list[Check],
    components: dict[str, dict[str, str]],
    extra: dict[str, Any],
    *,
    started: float,
    tmp_name: str,
    command: str,
) -> str:
    passed = sum(1 for check in checks if check.ok)
    failed = len(checks) - passed
    status = "通过" if failed == 0 else "失败"
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    commit = _git("rev-parse", "--short", "HEAD")
    now = datetime.now(UTC).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    modes = "；".join(f"{name}={item['mode']}" for name, item in components.items())
    has_checker = "tun-cake-netlink-check" in components
    has_certwarden_probe = "certwarden-probe" in components
    has_cake_probe = "cake-control-probe" in components
    has_fwdstack_probe = "fwdstack-probe" in components
    has_tun_cake_probe = "tun-cake-probe" in components
    has_agent_runtime_probe = "agent-runtime-probe" in components
    has_agent_fleet_probe = "agent-fleet-probe" in components
    has_tracekit_probe = "tracekit-probe" in components
    real_components = "`platoon serve`（真实子进程 HTTP + tracekit）"
    if has_checker:
        real_components += (
            "，以及真实 `tun-cake` 二进制执行的 `netlink check`"
            "（仅验证八跳健康、Prometheus 指标与共享 trace 文件契约，"
            "tun-cake 跳本身仍为合同替身）"
        )
    if has_certwarden_probe:
        real_components += (
            "，以及真实 `certwarden`（`warden-server`）边界探针"
            "（仅以隔离临时配置校验 `/healthz`、`/readyz` 与 Prometheus `/metrics` 表面契约，"
            "并记录 `/version`、`/api/trace/tail` 缺失差异，certwarden 跳本身仍为合同替身）"
        )
    if has_cake_probe:
        real_components += (
            "，以及真实 `cake-control` 边界探针"
            "（仅以隔离临时配置校验 Bearer 认证、`/v1/healthz`、`/v1/version`、"
            "未激活策略时 `/v1/readyz` 返回 503 与 Prometheus `/metrics` 表面契约，"
            "并记录 `/v1` 前缀与顶层缺失差异，cake-control 跳本身仍为合同替身）"
        )
    if has_fwdstack_probe:
        real_components += (
            "，以及真实 `fwdstack` 数据面边界探针"
            "（以隔离临时配置校验 `-version`、`-platform-info`、`-check-config`、"
            "`-print-config` 与 `-run-for` 有界生命周期及 tracekit NDJSON，"
            "并记录缺少 HTTP 标准接口的契约差异，fwdstack 跳本身仍为合同替身）"
        )
    if has_tun_cake_probe:
        real_components += (
            "，以及真实 `tun-cake` 数据面边界探针"
            "（在隔离临时配置与临时 TUN 名称下校验 CLI/配置、`/healthz`、`/metrics`、"
            "`/status`、`/version` 与 tracekit `session.start`/`session.stop`，"
            "并记录缺少 trace tail 的契约差异，tun-cake 跳本身仍为合同替身）"
        )
    if has_agent_runtime_probe:
        real_components += (
            "，以及真实 `agent-runtime` 边界探针"
            "（以隔离恢复模式配置校验 `version`/`doctor`/`serve`、I2 公开 `/healthz`、"
            "`/version`、`/metrics`、`/api/trace/tail`、Bearer `/v1/*` 与 tracekit 生命周期；"
            "agent-runtime 不属于 I5 八跳）"
        )
    if has_agent_fleet_probe:
        real_components += (
            "，以及真实 `agent-fleet` 边界探针"
            "（以隔离 SQLite/锁/token 配置校验 `version`/`doctor`/`coord`、公开 "
            "`/v1/healthz`、`/v1/version`、Bearer `/v1/nodes` 与 `/v1/metrics`，"
            "并记录 `/v1` 前缀、metrics 认证与缺少标准接口/trace tail 的契约差异；"
            "agent-fleet 不属于 I5 八跳）"
        )
    if has_tracekit_probe:
        real_components += (
            "，以及真实 `tracekit` CLI 闭环探针"
            "（在隔离聚合的 platoon 与八个合同替身 NDJSON 段上运行 `version`/`stats`/"
            "`query`/`tail`，校验修复重放八跳共享 trace id、`audit.fault`、"
            "`netlink.redispatch` 与 `platoon.redispatch` 可被真实 CLI 查询；"
            "tracekit 探针不替代八跳，也不证明真实网络数据面）"
        )
    lines = [
        "# P92 · I5 网络全家桶链路排练报告",
        "",
        f"> 生成时间：{now}",
        f"> 分支 / 提交：`{branch}` / `{commit}`",
        f"> 环境：Python {platform.python_version()}，{platform.system()} {platform.release()}",
        f"> 命令：`{_sanitize(command, tmp_name=tmp_name).replace('`', '')}`",
        f"> 结论：**{status}**（{passed}/{len(checks)}）",
        "",
        "## 组件模式",
        "",
        "| 组件 | 模式 | 说明 |",
        "| --- | --- | --- |",
    ]
    for name, item in components.items():
        lines.append(
            f"| {_escape(name)} | `{_escape(item['mode'])}` | "
            f"{_escape(_sanitize(item['detail'], tmp_name=tmp_name))} |"
        )
    lines.extend(
        [
            "",
            "## 链路参数",
            "",
            f"- chain id：`{extra.get('chain_id', CHAIN_ID)}`",
            f"- 主 trace id：`{extra.get('trace_id', '-')}`",
            f"- 修复重放 trace id：`{extra.get('repaired_trace_id', '-')}`",
            f"- 注入故障跳：`{extra.get('fault_hop', '-')}`",
            f"- 重派任务：`{extra.get('task_id', '-') or '-'}`",
            f"- tun-cake netlink 检查：`{extra.get('tun_cake_check', 'not_run')}`",
            f"- 真实服务探针：certwarden_probe={extra.get('certwarden_probe', 'not_run')}；"
            f"cake_control_probe={extra.get('cake_control_probe', 'not_run')}；"
            f"fwdstack_probe={extra.get('fwdstack_probe', 'not_run')}；"
            f"tun_cake_probe={extra.get('tun_cake_probe', 'not_run')}；"
            f"agent_runtime_probe={extra.get('agent_runtime_probe', 'not_run')}；"
            f"agent_fleet_probe={extra.get('agent_fleet_probe', 'not_run')}",
            f"- 真实 tracekit 闭环探针：tracekit_probe={extra.get('tracekit_probe', 'not_run')}",
            _trace_boundary_line(extra.get("trace_boundary")),
            _trace_contract_line(extra.get("trace_contract")),
            _tracekit_evidence_line(extra.get("tracekit_evidence")),
            "",
            "## 检查明细",
            "",
            "| # | 阶段 | 检查 | 实际 | 结果 |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for index, check in enumerate(checks, 1):
        outcome = "通过" if check.ok else "失败"
        lines.append(
            f"| {index} | {_escape(check.section)} | {_escape(check.title)} | "
            f"{_escape(_sanitize(check.detail, tmp_name=tmp_name))} | {outcome} |"
        )
    lines.extend(
        [
            "",
            "## 边界与未宣称项",
            "",
            f"- 本次真实组件：{real_components}；quicktunnel、cake-control、tun-cake、"
            "fwdstack、certwarden、certmesh、logboat、gopaste 八个 I5 链路跳仍全部为明确"
            "标注的进程内合同替身，不是八跳链路使用的真实服务进程；即使运行 certwarden / "
            "cake-control / fwdstack / tun-cake / agent-runtime / agent-fleet 边界探针或 "
            "tracekit CLI 闭环探针，也不会把真实探针进程接入八跳链路。",
            "- 合同替身实现了 I2 的 `/healthz`、Prometheus 文本 `/metrics`、`/version`、"
            "`/api/trace/tail` 与链路动作，并写入 `netlink.hop.start` / `netlink.hop.end` / "
            "`audit.chain` / `audit.fault` / `netlink.redispatch` 事件；这些结果只证明 platoon "
            "侧重派、tracekit 链路与 tun-cake `netlink check` 解析契约，不证明各真实网络服务"
            "的转发、证书签发、审计或分享能力。",
            "- 真实 `certwarden` 探针（`warden-server serve`）只验证隔离临时配置、数据目录与"
            "备份目录下单进程的 HTTP 表面契约：`/healthz` 返回纯文本 `ok`、`/readyz` 返回 "
            "200 `ready`（database/master_key/token_signing_key 均 ok）、`/metrics` 为含 "
            "`certwarden_http_requests_total` 的 Prometheus 文本，但 `/version` 与 "
            "`/api/trace/tail` 为 404，与 I2 统一 JSON `/healthz` / `/version` / trace 尾部契约"
            "存在差异。探针不执行证书签发、分发或真实 tracekit 事件串联。",
            "- 真实 `cake-control` 探针（`cake-control -config`，`require_dataplane: false`）只"
            "验证隔离临时 SQLite/Unix socket 下单进程的 HTTP 表面契约：所有路由要求 Bearer "
            "认证（无认证 `/v1/healthz` 与 `/metrics` 返回 401 `server.unauthorized`），"
            '`/v1/healthz` 为 `{"status":"ok"}`、`/v1/version` 的 `apiVersion` 为 '
            "`cake-control/v1`、`/metrics` 为含 `cake_control_build_info` 的 Prometheus 文本，"
            "但未激活策略时 `/v1/readyz` 返回 503 `server.not_ready`（detail "
            "`state=pending applied=0`），顶层 `/healthz`、`/version`、`/api/trace/tail` 为 "
            "404，与 I2 统一契约存在差异。探针不创建/激活策略、不运行数据面，也不证明真实"
            "整形或转发能力。",
            "- 真实 `fwdstack` 探针（`fwdstack -version/-platform-info/-config/-run-for`）只"
            "验证隔离临时配置、无接口/无路由模式下单进程 CLI 表面与有界数据面生命周期："
            "配置校验与回显成功，`-run-for` 启动并输出 `forwarding=udp` 后按 "
            "`run_for_elapsed` 正常停止，tracekit NDJSON 含同一 trace id 的 "
            "`dataplane.start` / `dataplane.stop`；但 fwdstack 当前没有 HTTP `/healthz`、"
            "`/metrics`、`/version`、`/api/trace/tail` 端点或监听参数（`-listen` 被拒绝），"
            "与 I2 统一 HTTP 接口契约存在差异。探针不打开真实 TUN、不验证转发数据面、"
            "NAT 或端口映射能力。",
            "- 真实 `tun-cake` 数据面探针（`tun-cake -run`，隔离临时配置、临时 TUN 名称、"
            "随机空闲端口的 `-metrics-listen` 与独立 trace 目录）只验证单进程 CLI/配置、"
            "HTTP `/healthz`（JSON `ok`/`ready`）、`/metrics`（含 `tun_cake_build_info` 与 "
            "`tun_cake_up` 的 Prometheus 文本）、`/status`、`/version` 与 tracekit "
            "`session.start`/`session.stop` 共享 trace id；`/api/trace/tail` 为 404，"
            "与 I2 标准接口存在差异；探针不发送真实数据包、不验证整形队列、转发或策略效果，"
            "真实二进制需要可用的 TUN 设备/权限（测试替身不创建 TUN）。",
            "- 真实 `agent-runtime` 探针（隔离临时配置、`provider.base_url` 为空进入仅恢复"
            "模式）校验 `version`、`doctor`、`serve`、公开 `/healthz`、`/version`、"
            "`/metrics`（Prometheus 文本与 `?format=json`）、`/api/trace/tail`、Bearer 保护的"
            "`/v1/healthz` / `/v1/version` 与 tracekit `process.start`/`process.stop` / "
            "`api.request` 共享 trace id；探针不调用模型、不运行会话、工具或沙箱任务，"
            "不证明真实 provider/凭据/任务执行能力。",
            "- 真实 `agent-fleet` 探针（隔离临时配置、SQLite 数据目录、coordinator 锁与 "
            "`0600` token 文件）校验 `version`、`doctor`、`coord`、公开 `/v1/healthz`、"
            "`/v1/version`、Bearer 保护的 `/v1/nodes` `/v1/metrics`（Prometheus 文本），并"
            "记录顶层 `/healthz`、`/version`、`/metrics`、`/api/trace/tail` 为 404 与 "
            "`/v1/metrics` 需要认证的 I2 契约差异；agent-fleet 未接入 tracekit，探针不注册"
            "节点、不创建任务、不验证调度、SSE 或 agent-runtime 真实执行链。",
            "- 真实 `tracekit` CLI 闭环探针（`tracekit version` / `stats` / `query` / `tail`）"
            "只读取隔离临时目录中由真实 platoon `/api/trace/tail` 与八个合同替身写出的 "
            "NDJSON 段副本，验证同一修复重放 trace id 的八跳事件、`audit.fault`、"
            "`netlink.redispatch` 与 `platoon.redispatch` 可由真实 CLI 统计、过滤查询并生成 "
            "tail 快照；不证明真实网络服务写入 trace，也不接入真实八跳链路。",
            "- quicktunnel、certmesh、logboat、gopaste 当前仍是设计阶段，fwdstack 的 "
            "conntrack/NAT/端口映射与 cake-control 上游接线仍未完成；本轮不宣称 I5 网络"
            "全家桶已在真实集群或真实八项目上完成，也不宣称 15 个项目全量真实联调完成。",
            "- 故障由排练脚本在指定跳的合同替身上注入（链路动作返回 503），修复动作同样由脚本"
            "清除故障；platoon 重派任务以组织脚本交付 `i5-netlink-repair` 记录修复收口。",
            f"- 汇总：组件模式 {modes}；耗时 {time.monotonic() - started:.1f}s。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P92 I5 网络全家桶链路排练")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT, help="Markdown 报告路径")
    parser.add_argument(
        "--fault-hop",
        default="certmesh",
        help=f"注入故障的跳（可选：{', '.join(HOP_NAMES)}；默认 certmesh）",
    )
    parser.add_argument(
        "--contract-doubles",
        action="store_true",
        help="声明八个 I5 网络服务使用合同替身；未指定 --tun-cake 时不自动搜索检查器",
    )
    parser.add_argument(
        "--tun-cake",
        metavar="PATH",
        help="真实 tun-cake 可执行文件，用于运行 netlink check 校验注册表与共享 trace",
    )
    parser.add_argument(
        "--certwarden",
        metavar="PATH",
        help="真实 certwarden warden-server 可执行文件，用于独立边界探针（不替代合同替身跳）",
    )
    parser.add_argument(
        "--cake-control",
        metavar="PATH",
        help="真实 cake-control 可执行文件，用于独立边界探针（不替代合同替身跳）",
    )
    parser.add_argument(
        "--fwdstack",
        metavar="PATH",
        help="真实 fwdstack 可执行文件，用于独立数据面边界探针（不替代合同替身跳）",
    )
    parser.add_argument(
        "--tun-cake-probe",
        metavar="PATH",
        help="真实 tun-cake 可执行文件，用于独立数据面 HTTP/tracekit 边界探针（不替代合同替身跳）",
    )
    parser.add_argument(
        "--agent-runtime",
        metavar="PATH",
        help="真实 agent-runtime 可执行文件，用于独立 I2 边界探针（不替代合同替身跳）",
    )
    parser.add_argument(
        "--agent-fleet",
        metavar="PATH",
        help="真实 agent-fleet 可执行文件，用于独立 I2 边界探针（不替代合同替身跳）",
    )
    parser.add_argument(
        "--tracekit",
        metavar="PATH",
        help="真实 tracekit CLI 可执行文件，用于隔离聚合 trace 的 stats/query/tail 闭环探针",
    )
    parser.add_argument(
        "--require-real",
        action="store_true",
        help="要求真实 tun-cake 可执行文件执行 netlink check",
    )
    parser.add_argument("--json", action="store_true", help="向 stdout 输出 JSON 摘要")
    args = parser.parse_args(argv)

    if args.fault_hop not in HOP_NAMES:
        print(
            f"错误：未知故障跳 {args.fault_hop!r}；可选：{', '.join(HOP_NAMES)}",
            file=sys.stderr,
        )
        return 1

    try:
        tun_cake_binary = _resolve_tun_cake(args.tun_cake, contract_doubles=args.contract_doubles)
        certwarden_binary = _resolve_service_binary(args.certwarden, name="certwarden")
        cake_control_binary = _resolve_service_binary(args.cake_control, name="cake-control")
        fwdstack_binary = _resolve_service_binary(args.fwdstack, name="fwdstack")
        tun_cake_probe_binary = _resolve_service_binary(args.tun_cake_probe, name="tun-cake-probe")
        agent_runtime_binary = _resolve_service_binary(args.agent_runtime, name="agent-runtime")
        agent_fleet_binary = _resolve_service_binary(args.agent_fleet, name="agent-fleet")
        tracekit_binary = _resolve_service_binary(args.tracekit, name="tracekit")
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    if args.require_real and tun_cake_binary is None:
        print(
            "错误：--require-real 需要真实 tun-cake 可执行文件（可用 --tun-cake 指定）",
            file=sys.stderr,
        )
        return 1

    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="platoon-p92-i5-") as tmp_name:
        checks, components, extra = _collect(
            Path(tmp_name),
            fault_hop=args.fault_hop,
            tun_cake_binary=tun_cake_binary,
            certwarden_binary=certwarden_binary,
            cake_control_binary=cake_control_binary,
            fwdstack_binary=fwdstack_binary,
            tun_cake_probe_binary=tun_cake_probe_binary,
            agent_runtime_binary=agent_runtime_binary,
            agent_fleet_binary=agent_fleet_binary,
            tracekit_binary=tracekit_binary,
        )
        report_text = _render(
            checks,
            components,
            extra,
            started=started,
            tmp_name=tmp_name,
            command=_command_line(),
        )

    report = args.report
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(report_text, encoding="utf-8")

    passed = sum(1 for check in checks if check.ok)
    summary = {
        "ok": passed == len(checks),
        "total": len(checks),
        "passed": passed,
        "failed": len(checks) - passed,
        "report": str(report),
        "components": components,
        "chain_id": extra.get("chain_id", CHAIN_ID),
        "trace_id": extra.get("trace_id", ""),
        "fault_hop": extra.get("fault_hop", args.fault_hop),
        "failed_hop": extra.get("failed_hop", ""),
        "fault_completed": extra.get("fault_completed", 0),
        "fault_health_status": extra.get("fault_health_status", 0),
        "task_id": extra.get("task_id", ""),
        "repaired_trace_id": extra.get("repaired_trace_id", ""),
        "redispatch_trace_id": extra.get("redispatch_trace_id", ""),
        "trace_boundary": extra.get("trace_boundary", {}),
        "trace_boundary_ok": bool(
            isinstance(extra.get("trace_boundary"), dict) and extra["trace_boundary"].get("ok") is True
        ),
        "trace_contract": extra.get("trace_contract", {}),
        "trace_contract_ok": bool(
            isinstance(extra.get("trace_contract"), dict) and extra["trace_contract"].get("ok") is True
        ),
        "tracekit_evidence": extra.get("tracekit_evidence", {}),
        "tracekit_probe_ok": bool(
            isinstance(extra.get("tracekit_evidence"), dict) and extra["tracekit_evidence"].get("ok") is True
        ),
        "tun_cake_check": extra.get("tun_cake_check", "not_run"),
        "certwarden_probe": extra.get("certwarden_probe", "not_run"),
        "cake_control_probe": extra.get("cake_control_probe", "not_run"),
        "fwdstack_probe": extra.get("fwdstack_probe", "not_run"),
        "tun_cake_probe": extra.get("tun_cake_probe", "not_run"),
        "agent_runtime_probe": extra.get("agent_runtime_probe", "not_run"),
        "agent_fleet_probe": extra.get("agent_fleet_probe", "not_run"),
        "tracekit_probe": extra.get("tracekit_probe", "not_run"),
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(f"验收报告：{report}")
        print(f"结果：{passed}/{len(checks)} 通过")
        for check in checks:
            if not check.ok:
                print(f"FAIL {check.section} / {check.title}: {check.detail}", file=sys.stderr)
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
