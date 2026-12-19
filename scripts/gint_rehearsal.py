#!/usr/bin/env python3
"""P86 G-INT 故障注入闭环排练：探测发现 → trace 定位 → 重派 → 修复 → 看板可见。

默认优先使用 PATH 中的真实 ``watchtower-go`` / ``nexus-ui`` / ``floweye`` 可执行文件，
缺失的组件回退到明确标注的合同替身；也可用 ``--watchtower``、``--nexus-ui``、
``--floweye`` 指定二进制，或用 ``--contract-doubles`` 强制全部替身（CI / 无 Go 环境）。
``--require-real`` 要求目标服务、巡检器与看板三者都使用真实二进制。

排练始终启动真实 ``platoon serve`` HTTP 服务并开启 tracekit：

1. 对目标服务注入一次模拟故障（替身返回 503；真实 floweye 由脚本停止进程）；
2. watchtower-go（或替身）连续探测失败达到阈值后调用 ``POST /api/redispatch``；
3. 从 platoon ``/api/trace/tail`` 定位 ``platoon.redispatch`` trace 事件与任务 ID；
4. platoon 组织脚本承接重派任务并交付修复结果，随后脚本恢复目标服务；
5. 修复后 watchtower 不再重复重派，nexus-ui 全程可见故障、trace 与恢复。

用法::

    python scripts/gint_rehearsal.py --report docs/acceptance/p86-gint-rehearsal.md
    python scripts/gint_rehearsal.py --contract-doubles --json
    python scripts/gint_rehearsal.py \\
        --watchtower /tmp/opencode/p86-bin/watchtower \\
        --nexus-ui /tmp/opencode/p86-bin/nexus-ui \\
        --floweye /tmp/opencode/p86-bin/floweye --require-real
"""

from __future__ import annotations

import argparse
import contextlib
import html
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
DEFAULT_REPORT = ROOT / "docs" / "acceptance" / "p86-gint-rehearsal.md"
TARGET_SERVICE = "floweye"
FAIL_THRESHOLD = 2
TERMINAL_STATES = {"succeeded", "failed", "cancelled"}

ORG_SPEC = """\
org: gint-rehearsal
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
"""

ORG_SCRIPT = """\
pm:
  - {action: deliver, status: success, artifact: gint-repair}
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


def _http_request(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout: float = 3.0,
) -> tuple[int, str]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json, text/plain;q=0.9, */*;q=0.5"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = Request(url, data=data, method=method, headers=headers)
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


def _read_json_file(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _read_events(path: Path) -> list[dict[str, Any]]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    events: list[dict[str, Any]] = []
    for line in lines:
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
        except Exception as exc:  # pragma: no cover - 仅在排练失败时用于诊断
            last = f"{type(exc).__name__}: {exc}"
        else:
            if value:
                return value
            last = value
        time.sleep(interval)
    raise RuntimeError(f"等待超时：{description}（最后状态：{last!r}）")


def _service_state(state_path: Path, service: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
    state = _read_json_file(state_path)
    for item in state.get("results", []):
        if isinstance(item, dict) and item.get("service") == service:
            return state, item
    return state, None


def _terminate(proc: subprocess.Popen[str] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    with contextlib.suppress(OSError):
        proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(OSError):
            proc.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=5)


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class _TargetState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.fault = False
        self.requests = 0
        self.errors = 0
        self.started = time.monotonic()
        self.trace_lines: list[str] = []

    def set_fault(self, active: bool) -> None:
        with self.lock:
            self.fault = active
            event = "fault.injected" if active else "fault.repaired"
            self.trace_lines.append(
                json.dumps(
                    {
                        "v": 1,
                        "ts": _now(),
                        "level": "warn" if active else "info",
                        "trace": f"0x{time.time_ns():016x}",
                        "event": event,
                        "kv": {
                            "service": TARGET_SERVICE,
                            "fault": "healthz_503" if active else "none",
                            "mode": "contract_double",
                        },
                    },
                    ensure_ascii=False,
                )
            )

    def snapshot(self) -> tuple[bool, int, int, float, str]:
        with self.lock:
            trace = "\n".join(self.trace_lines) + ("\n" if self.trace_lines else "")
            return (
                self.fault,
                self.requests,
                self.errors,
                max(time.monotonic() - self.started, 0.0),
                trace,
            )


class TargetController:
    """可控故障目标：合同替身（503/200）或真实 floweye 进程（停止/重启）。"""

    def __init__(self, *, port: int, binary: str | None, tmp: Path) -> None:
        self.port = port
        self.binary = binary
        self.tmp = tmp
        self.mode = "real_binary" if binary else "contract_double"
        self.detail = binary or "in-process 503/200 contract double"
        self.base_url = f"http://127.0.0.1:{port}"
        self.trace_path = "/v1/trace/tail?limit=20" if binary else "/api/trace/tail"
        self._state: _TargetState | None = None
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None
        self._proc: subprocess.Popen[str] | None = None
        self._log_path = tmp / "floweye.log"
        self._log_file: Any = None

    def start(self) -> None:
        if self.binary is None:
            state = _TargetState()
            self._state = state
            trace_path = self.trace_path

            class Handler(BaseHTTPRequestHandler):
                def log_message(self, format: str, *args: Any) -> None:
                    return

                def do_GET(self) -> None:
                    path = urlsplit(self.path).path
                    fault, requests, errors, uptime, trace = state.snapshot()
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
                            "version": "0.1.0-gint-double",
                        }
                        self._send(status, "application/json; charset=utf-8", json.dumps(body))
                        return
                    if path == "/metrics":
                        with state.lock:
                            state.requests += 1
                        body = {
                            "requests_total": requests,
                            "errors_total": errors,
                            "latency_ms_p99": 1.0,
                        }
                        self._send(200, "application/json; charset=utf-8", json.dumps(body))
                        return
                    if path == trace_path:
                        with state.lock:
                            state.requests += 1
                        self._send(200, "text/plain; charset=utf-8", trace)
                        return
                    self._send(404, "application/json; charset=utf-8", '{"error":"not_found"}')

                def _send(self, status: int, content_type: str, body: str) -> None:
                    data = body.encode("utf-8")
                    self.send_response(status)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)

            self._server = _Server(("127.0.0.1", self.port), Handler)
            self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()
            return

        self._launch_real()

    def _launch_real(self) -> None:
        assert self.binary is not None
        self._log_file = self._log_path.open("a", encoding="utf-8")
        command = [
            self.binary,
            "-addr",
            f"127.0.0.1:{self.port}",
            "-mode",
            "all",
            "-data-dir",
            str(self.tmp / "floweye-data"),
            "-trace-dir",
            str(self.tmp / "floweye-trace"),
        ]
        env = os.environ.copy()
        for key in ("PLTN_ADDR", "PLTN_MODE", "PLTN_DATA_DIR", "PLTN_TRACE_DIR", "PLTN_TOKEN"):
            env.pop(key, None)
        self._proc = subprocess.Popen(
            command,
            cwd=self.tmp,
            env=env,
            text=True,
            stdout=self._log_file,
            stderr=self._log_file,
        )
        _wait_until(
            lambda: _http_request(f"{self.base_url}/healthz", timeout=1.0)[0] == 200,
            timeout=10.0,
            interval=0.01,
            description="真实 floweye 启动健康检查",
        )

    def inject_fault(self) -> None:
        if self.binary is None:
            assert self._state is not None
            self._state.set_fault(True)
            return
        _terminate(self._proc)
        self._proc = None
        _wait_until(
            lambda: _http_request(f"{self.base_url}/healthz", timeout=1.0)[0] != 200,
            timeout=5.0,
            interval=0.01,
            description="真实 floweye 故障注入（进程停止）",
        )

    def repair(self) -> None:
        if self.binary is None:
            assert self._state is not None
            self._state.set_fault(False)
            return
        if self._proc is None or self._proc.poll() is not None:
            self._launch_real()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            if self._thread is not None:
                self._thread.join(timeout=3)
            self._server = None
        _terminate(self._proc)
        self._proc = None
        if self._log_file is not None:
            self._log_file.close()
            self._log_file = None


class WatchtowerDouble:
    """watchtower-go 合同替身：同样的探测、阈值、重派、状态与事件形状。"""

    def __init__(
        self,
        *,
        services: list[dict[str, str]],
        platoon_url: str,
        state_path: Path,
        events_path: Path,
    ) -> None:
        self.services = services
        self.platoon_url = platoon_url
        self.state_path = state_path
        self.events_path = events_path
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def mode(self) -> str:
        return "contract_double"

    @property
    def detail(self) -> str:
        return "in-process probe/threshold/redispatch contract double"

    def start(self) -> None:
        self.events_path.write_text("", encoding="utf-8")
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

    def _emit(self, event: dict[str, Any]) -> None:
        with self.events_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")

    def _run(self) -> None:
        failures = {service["name"]: 0 for service in self.services}
        last_dispatch: dict[str, dict[str, Any]] = {}
        round_number = 0
        while not self._stop.is_set():
            round_number += 1
            results: list[dict[str, Any]] = []
            for service in self.services:
                name = service["name"]
                health_url = service["base_url"].rstrip("/") + "/" + service["health"].lstrip("/")
                status, _ = _http_request(health_url, timeout=1.0)
                ok = status == 200
                if ok:
                    failures[name] = 0
                    last_dispatch.pop(name, None)
                else:
                    failures[name] += 1
                tripped = (not ok) and failures[name] == FAIL_THRESHOLD
                if tripped:
                    payload = {
                        "work_package": f"watchtower:{name}",
                        "reason": "health check failed",
                        "service": name,
                        "detail": f"GET {health_url}: HTTP {status}",
                    }
                    status_code, _ = _http_request(
                        f"{self.platoon_url}/api/redispatch",
                        method="POST",
                        payload=payload,
                        timeout=3.0,
                    )
                    record = {
                        "at": _now(),
                        "work_package": f"watchtower:{name}",
                        "reason": "health check failed",
                        "ok": 200 <= status_code < 300,
                        "status_code": status_code,
                        "attempts": 1,
                    }
                    last_dispatch[name] = record
                    self._emit(
                        {
                            "kind": "redispatch",
                            "round": round_number,
                            "at": record["at"],
                            "service": name,
                            "work_package": record["work_package"],
                            "reason": record["reason"],
                            "ok": record["ok"],
                            "status_code": status_code,
                            "attempts": 1,
                        }
                    )
                result: dict[str, Any] = {
                    "service": name,
                    "health_url": health_url,
                    "metrics_url": service["base_url"].rstrip("/") + "/metrics",
                    "trace_url": service["base_url"].rstrip("/") + "/" + service["trace"].lstrip("/"),
                    "ok": ok,
                    "status_code": status,
                    "error": "" if ok else f"HTTP {status}",
                    "latency_ms": 1,
                    "checked_at": _now(),
                    "consecutive_failures": failures[name],
                    "unhealthy": failures[name] >= FAIL_THRESHOLD,
                }
                if not ok and name in last_dispatch:
                    result["redispatch"] = dict(last_dispatch[name])
                self._emit(
                    {
                        "kind": "probe",
                        "round": round_number,
                        "at": result["checked_at"],
                        "service": name,
                        "url": health_url,
                        "ok": ok,
                        "status_code": status,
                        "latency_ms": 1,
                        "consecutive_failures": failures[name],
                        "unhealthy": result["unhealthy"],
                    }
                )
                results.append(result)
            _write_json_atomic(
                self.state_path,
                {
                    "schema_version": 1,
                    "updated_at": _now(),
                    "fail_threshold": FAIL_THRESHOLD,
                    "round": round_number,
                    "results": results,
                },
            )
            self._stop.wait(0.05)


class WatchtowerController:
    def __init__(
        self,
        *,
        binary: str | None,
        services: list[dict[str, str]],
        registry_path: Path,
        platoon_url: str,
        state_path: Path,
        events_path: Path,
        log_path: Path,
    ) -> None:
        self.binary = binary
        self.services = services
        self.registry_path = registry_path
        self.platoon_url = platoon_url
        self.state_path = state_path
        self.events_path = events_path
        self.log_path = log_path
        self.mode = "real_binary" if binary else "contract_double"
        self.detail = binary or "in-process probe/threshold/redispatch contract double"
        self._double: WatchtowerDouble | None = None
        self._proc: subprocess.Popen[str] | None = None
        self._stdout: Any = None
        self._stderr: Any = None

    def start(self) -> None:
        if self.binary is None:
            self._double = WatchtowerDouble(
                services=self.services,
                platoon_url=self.platoon_url,
                state_path=self.state_path,
                events_path=self.events_path,
            )
            self._double.start()
            return
        self._stdout = self.events_path.open("w", encoding="utf-8")
        self._stderr = self.log_path.open("w", encoding="utf-8")
        env = os.environ.copy()
        env.pop("PLATOON_TOKEN", None)
        env.pop("WATCHTOWER_REGISTRY", None)
        command = [
            self.binary,
            "-registry",
            str(self.registry_path),
            "-interval",
            "100ms",
            "-fail-threshold",
            str(FAIL_THRESHOLD),
            "-platoon-url",
            self.platoon_url,
            "-state",
            str(self.state_path),
            "-probe-timeout",
            "1s",
            "-retry",
            "1",
            "-retry-backoff",
            "50ms",
        ]
        self._proc = subprocess.Popen(
            command,
            cwd=self.registry_path.parent,
            env=env,
            text=True,
            stdout=self._stdout,
            stderr=self._stderr,
        )

    def stop(self) -> None:
        if self._double is not None:
            self._double.stop()
            self._double = None
        _terminate(self._proc)
        self._proc = None
        for handle in (self._stdout, self._stderr):
            if handle is not None:
                handle.close()
        self._stdout = None
        self._stderr = None


class _NexusDoubleState:
    def __init__(
        self,
        *,
        services: list[dict[str, str]],
        registry_path: Path,
        platoon_url: str,
        trace_lines: int = 100,
    ) -> None:
        self.services = services
        self.registry_path = registry_path
        self.platoon_url = platoon_url
        self.trace_lines = trace_lines

    def dashboard(self) -> dict[str, Any]:
        generated = _now()
        rows: list[dict[str, Any]] = []
        errors_total = 0
        for service in self.services:
            base = service["base_url"].rstrip("/")
            health_status, health_body = _http_request(f"{base}/healthz", timeout=1.0)
            metrics_status, metrics_body = _http_request(f"{base}/metrics", timeout=1.0)
            trace_status, trace_body = _http_request(f"{base}/{service['trace'].lstrip('/')}", timeout=1.0)
            health_payload = _json(health_body)
            if isinstance(health_payload, dict):
                health_ok = bool(health_payload.get("ok"))
                health_error = "" if health_status == 200 and health_ok else f"HTTP {health_status}"
                health = {
                    "ok": health_ok,
                    "status_code": health_status,
                    "latency_ms": 1.0,
                    "status": str(health_payload.get("status", "")),
                    "version": str(health_payload.get("version", "")),
                    "uptime": str(health_payload.get("uptime", "")),
                    "error": health_error,
                }
            else:
                health_ok = health_status == 200
                health = {
                    "ok": health_ok,
                    "status_code": health_status,
                    "latency_ms": 1.0,
                    "error": "" if health_ok else f"HTTP {health_status}",
                }
            metrics = {"status_code": metrics_status, "latency_ms": 1.0, "summary": {}}
            if not 200 <= metrics_status < 300:
                metrics["error"] = f"HTTP {metrics_status}"
            else:
                metrics["format"] = "json" if metrics_body.lstrip().startswith("{") else "prometheus"
                metrics["summary"] = _summarize_metrics(metrics_body)
            lines = trace_body.splitlines()
            trace = {
                "status_code": trace_status,
                "latency_ms": 1.0,
                "lines": lines[-self.trace_lines :] if 200 <= trace_status < 300 else [],
                "total_lines": len(lines),
            }
            if not 200 <= trace_status < 300:
                trace["error"] = f"HTTP {trace_status}"
            errors: list[str] = []
            if health["error"]:
                errors.append(f"health: {health['error']}")
            if metrics.get("error"):
                errors.append(f"metrics: {metrics['error']}")
            if trace.get("error"):
                errors.append(f"trace: {trace['error']}")
            metrics_ok = not metrics.get("error")
            trace_ok = not trace.get("error")
            healthy = not health["error"] and health["ok"]
            if healthy and metrics_ok and trace_ok:
                status = "ok"
            elif healthy or metrics_ok or trace_ok:
                status = "degraded"
            else:
                status = "down"
            errors_total += len(errors)
            rows.append(
                {
                    "name": service["name"],
                    "base_url": base,
                    "healthy": healthy,
                    "status": status,
                    "health": health,
                    "metrics": metrics,
                    "trace": trace,
                    "errors": errors,
                    "checked_at": generated,
                }
            )
        healthy_count = sum(1 for row in rows if row["healthy"])
        return {
            "generated_at": generated,
            "duration_ms": 1.0,
            "registry_path": str(self.registry_path),
            "summary": {
                "total": len(rows),
                "healthy": healthy_count,
                "unhealthy": len(rows) - healthy_count,
                "degraded": sum(1 for row in rows if row["status"] == "degraded"),
                "errors": errors_total,
            },
            "services": rows,
            "warnings": [],
        }

    def render_html(self, report: dict[str, Any]) -> str:
        labels = {"ok": "正常", "degraded": "降级", "down": "故障"}
        cards: list[str] = []
        for row in report["services"]:
            trace_text = "\n".join(row["trace"]["lines"]) or "无 trace 数据"
            cards.append(
                "<article>"
                f"<h2>{html.escape(row['name'])}</h2>"
                f"<span>{labels.get(row['status'], row['status'])}</span>"
                f"<pre>{html.escape(trace_text)}</pre>"
                "</article>"
            )
        return (
            "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
            "<title>Nexus 驾驶舱</title></head><body>"
            "<h1>Nexus 驾驶舱</h1>" + "".join(cards) + "</body></html>"
        )


def _summarize_metrics(body: str) -> dict[str, Any]:
    trimmed = body.strip()
    if not trimmed:
        return {"lines": 0}
    if trimmed.startswith("{"):
        payload = _json(trimmed)
        if isinstance(payload, dict):
            summary: dict[str, Any] = {"lines": 1}
            for key in ("requests_total", "errors_total", "latency_ms_p99"):
                if isinstance(payload.get(key), (int, float)):
                    summary[key] = float(payload[key])
            return summary
    summary = {"lines": len(trimmed.splitlines())}
    for line in trimmed.splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        name, raw = parts
        with contextlib.suppress(ValueError):
            value = float(raw)
            if name.endswith("requests_total"):
                summary.setdefault("requests_total", value)
            elif name.endswith("errors_total"):
                summary.setdefault("errors_total", value)
            elif name.endswith("latency_ms_p99"):
                summary.setdefault("latency_ms_p99", value)
    return summary


class NexusController:
    def __init__(
        self,
        *,
        binary: str | None,
        port: int,
        services: list[dict[str, str]],
        registry_path: Path,
        platoon_url: str,
        log_path: Path,
        tmp: Path,
    ) -> None:
        self.binary = binary
        self.port = port
        self.services = services
        self.registry_path = registry_path
        self.platoon_url = platoon_url
        self.log_path = log_path
        self.tmp = tmp
        self.base_url = f"http://127.0.0.1:{port}"
        self.mode = "real_binary" if binary else "contract_double"
        self.detail = binary or "in-process aggregator/redispatch contract double"
        self._state: _NexusDoubleState | None = None
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None
        self._proc: subprocess.Popen[str] | None = None
        self._log: Any = None

    def start(self) -> None:
        if self.binary is None:
            state = _NexusDoubleState(
                services=self.services,
                registry_path=self.registry_path,
                platoon_url=self.platoon_url,
            )
            self._state = state

            class Handler(BaseHTTPRequestHandler):
                def log_message(self, format: str, *args: Any) -> None:
                    return

                def do_GET(self) -> None:
                    path = urlsplit(self.path).path
                    if path == "/healthz":
                        self._send(
                            200,
                            "application/json; charset=utf-8",
                            json.dumps({"ok": True, "status": "ok", "version": "0.1.0-gint-double"}),
                        )
                        return
                    if path == "/api/dashboard":
                        self._send(
                            200,
                            "application/json; charset=utf-8",
                            json.dumps(state.dashboard(), ensure_ascii=False),
                        )
                        return
                    if path == "/":
                        self._send(
                            200,
                            "text/html; charset=utf-8",
                            state.render_html(state.dashboard()),
                        )
                        return
                    self._send(404, "application/json; charset=utf-8", '{"error":"not_found"}')

                def do_POST(self) -> None:
                    if urlsplit(self.path).path != "/api/redispatch":
                        self._send(404, "application/json; charset=utf-8", '{"error":"not_found"}')
                        return
                    length = int(self.headers.get("Content-Length", "0"))
                    raw = self.rfile.read(length).decode("utf-8", "replace")
                    payload = _json(raw)
                    if not isinstance(payload, dict):
                        self._send(400, "application/json; charset=utf-8", '{"error":"bad_request"}')
                        return
                    status, body = _http_request(
                        f"{state.platoon_url}/api/redispatch",
                        method="POST",
                        payload=payload,
                        timeout=5.0,
                    )
                    self._send(status, "application/json; charset=utf-8", body)

                def _send(self, status: int, content_type: str, body: str) -> None:
                    data = body.encode("utf-8")
                    self.send_response(status)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)

            self._server = _Server(("127.0.0.1", self.port), Handler)
            self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()
            return

        self._log = self.log_path.open("w", encoding="utf-8")
        env = os.environ.copy()
        env.pop("PLATOON_TOKEN", None)
        env.pop("NEXUS_REGISTRY", None)
        command = [
            self.binary,
            "-registry",
            str(self.registry_path),
            "-addr",
            f"127.0.0.1:{self.port}",
            "-redispatch-url",
            f"{self.platoon_url}/api/redispatch",
            "-timeout",
            "1s",
            "-trace-lines",
            "100",
        ]
        self._proc = subprocess.Popen(
            command,
            cwd=self.tmp,
            env=env,
            text=True,
            stdout=self._log,
            stderr=self._log,
        )

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            if self._thread is not None:
                self._thread.join(timeout=3)
            self._server = None
        _terminate(self._proc)
        self._proc = None
        if self._log is not None:
            self._log.close()
            self._log = None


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
        env["PLTN_TRACE_DIR"] = str(self.tmp / "trace")
        env["PLTN_TRACE_LEVEL"] = "info"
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
        _wait_until(
            lambda: _http_request(f"{self.base_url}/healthz", timeout=1.0)[0] == 200,
            timeout=15.0,
            interval=0.01,
            description="platoon serve 启动健康检查",
        )

    def stop(self) -> None:
        _terminate(self._proc)
        self._proc = None
        if self._log is not None:
            self._log.close()
            self._log = None


def _resolve_binary(explicit: str | None, names: tuple[str, ...], label: str) -> str | None:
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise ValueError(f"{label} 可执行文件不存在：{explicit}")
        return str(path.resolve())
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return None


def _registry_text(platoon_url: str, target: TargetController) -> str:
    return (
        "# P86 G-INT rehearsal registry (generated)\n\n"
        "```yaml\n"
        "services:\n"
        "  - name: platoon\n"
        f"    base_url: {platoon_url}\n"
        "    health: /healthz\n"
        "    metrics: /metrics\n"
        "    trace: /api/trace/tail\n"
        "  - name: floweye\n"
        f"    base_url: {target.base_url}\n"
        "    health: /healthz\n"
        "    metrics: /metrics\n"
        f"    trace: {target.trace_path}\n"
        "```\n"
    )


def _find_dashboard_service(report: dict[str, Any], name: str) -> dict[str, Any] | None:
    for row in report.get("services", []):
        if isinstance(row, dict) and row.get("name") == name:
            return row
    return None


def _parse_trace_lines(text: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in text.splitlines():
        item = _json(line)
        if isinstance(item, dict):
            events.append(item)
    return events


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
    floweye_binary: str | None,
    watchtower_binary: str | None,
    nexus_binary: str | None,
) -> tuple[list[Check], dict[str, dict[str, str]]]:
    checks: list[Check] = []
    platoon_port = _free_port()
    target_port = _free_port()
    nexus_port = _free_port()
    platoon_url = f"http://127.0.0.1:{platoon_port}"
    nexus_url = f"http://127.0.0.1:{nexus_port}"

    spec_path = tmp / "org.yaml"
    script_path = tmp / "turns.yaml"
    spec_path.write_text(ORG_SPEC, encoding="utf-8")
    script_path.write_text(ORG_SCRIPT, encoding="utf-8")

    target = TargetController(port=target_port, binary=floweye_binary, tmp=tmp)
    services = [
        {
            "name": "platoon",
            "base_url": platoon_url,
            "health": "/healthz",
            "metrics": "/metrics",
            "trace": "/api/trace/tail",
        },
        {
            "name": TARGET_SERVICE,
            "base_url": target.base_url,
            "health": "/healthz",
            "metrics": "/metrics",
            "trace": target.trace_path,
        },
    ]
    registry_path = tmp / "registry.md"
    registry_path.write_text(_registry_text(platoon_url, target), encoding="utf-8")
    state_path = tmp / "watchtower-state.json"
    events_path = tmp / "watchtower-events.jsonl"
    watchtower_log = tmp / "watchtower.log"

    components = {
        "platoon": {"mode": "python_subprocess", "detail": "python -m platoon serve (real HTTP + trace)"},
        TARGET_SERVICE: {"mode": target.mode, "detail": target.detail},
        "watchtower-go": {
            "mode": "real_binary" if watchtower_binary else "contract_double",
            "detail": watchtower_binary or "in-process probe/threshold/redispatch contract double",
        },
        "nexus-ui": {
            "mode": "real_binary" if nexus_binary else "contract_double",
            "detail": nexus_binary or "in-process aggregator/redispatch contract double",
        },
    }

    platoon = PlatoonServer(
        port=platoon_port,
        tmp=tmp,
        spec_path=spec_path,
        script_path=script_path,
        log_path=tmp / "platoon.log",
    )
    watchtower = WatchtowerController(
        binary=watchtower_binary,
        services=services,
        registry_path=registry_path,
        platoon_url=platoon_url,
        state_path=state_path,
        events_path=events_path,
        log_path=watchtower_log,
    )
    nexus = NexusController(
        binary=nexus_binary,
        port=nexus_port,
        services=services,
        registry_path=registry_path,
        platoon_url=platoon_url,
        log_path=tmp / "nexus-ui.log",
        tmp=tmp,
    )

    try:
        platoon.start()
        target.start()
        nexus.start()
        _wait_until(
            lambda: _http_request(f"{nexus_url}/healthz", timeout=1.0)[0] == 200,
            timeout=10.0,
            interval=0.01,
            description="nexus-ui 健康检查",
        )
        watchtower.start()
        _wait_until(
            lambda: (
                (item := _service_state(state_path, TARGET_SERVICE)[1]) is not None
                and item.get("ok") is True
                and item.get("unhealthy") is False
            ),
            timeout=10.0,
            interval=0.01,
            description="watchtower 首轮健康探测",
        )
        checks.append(
            Check(
                "准备",
                "真实 platoon、目标服务、巡检器与看板启动并完成健康基线",
                True,
                f"registry={registry_path.name}; platoon={components['platoon']['mode']}; "
                f"floweye={components[TARGET_SERVICE]['mode']}; "
                f"watchtower-go={components['watchtower-go']['mode']}; "
                f"nexus-ui={components['nexus-ui']['mode']}",
            )
        )

        target.inject_fault()
        _wait_until(
            lambda: _http_request(f"{target.base_url}/healthz", timeout=1.0)[0] != 200,
            timeout=5.0,
            interval=0.01,
            description="目标服务进入故障态",
        )

        def _detected() -> dict[str, Any] | None:
            _, item = _service_state(state_path, TARGET_SERVICE)
            if item is None or item.get("unhealthy") is not True:
                return None
            record = item.get("redispatch")
            if not isinstance(record, dict) or record.get("ok") is not True:
                return None
            return item

        detected = _wait_until(
            _detected,
            timeout=15.0,
            interval=0.01,
            description="watchtower 探测发现并成功重派",
        )
        events = _read_events(events_path)
        target_probes = [
            event
            for event in events
            if event.get("kind") == "probe" and event.get("service") == TARGET_SERVICE
        ]
        failed_probes = [event for event in target_probes if event.get("ok") is False]
        dispatch_events = [
            event
            for event in events
            if event.get("kind") == "redispatch" and event.get("service") == TARGET_SERVICE
        ]
        checks.append(
            Check(
                "探测发现",
                "watchtower 连续失败达到阈值并判定目标异常",
                len(failed_probes) >= FAIL_THRESHOLD
                and detected.get("consecutive_failures", 0) >= FAIL_THRESHOLD
                and bool(dispatch_events),
                f"consecutive_failures={detected.get('consecutive_failures')}; "
                f"failed_probes={len(failed_probes)}; redispatch_events={len(dispatch_events)}",
            )
        )

        record = detected["redispatch"]
        redispatch_ok = (
            record.get("ok") is True
            and record.get("status_code") == 202
            and record.get("work_package") == f"watchtower:{TARGET_SERVICE}"
        )
        checks.append(
            Check(
                "platoon 重派",
                "watchtower 调用 POST /api/redispatch 并收到 202",
                redispatch_ok,
                f"work_package={record.get('work_package')}; status={record.get('status_code')}; "
                f"attempts={record.get('attempts')}",
            )
        )

        trace_status, trace_text = _http_request(f"{platoon_url}/api/trace/tail?lines=500", timeout=2.0)
        trace_events = _parse_trace_lines(trace_text)
        redispatch_trace = [
            event
            for event in trace_events
            if event.get("event") == "platoon.redispatch"
            and isinstance(event.get("kv"), dict)
            and event["kv"].get("work_package") == f"watchtower:{TARGET_SERVICE}"
        ]
        trace_event = redispatch_trace[-1] if redispatch_trace else {}
        trace_id = str(trace_event.get("trace") or "")
        task_id = str((trace_event.get("kv") or {}).get("task") or "")
        checks.append(
            Check(
                "trace 定位",
                "platoon /api/trace/tail 可定位重派事件、trace id 与任务",
                trace_status == 200 and bool(trace_id) and bool(task_id),
                f"http={trace_status}; trace={trace_id or '-'}; task={task_id or '-'}; "
                f"events={len(redispatch_trace)}",
            )
        )

        def _fault_dashboard() -> dict[str, Any] | None:
            status, body = _http_request(f"{nexus_url}/api/dashboard", timeout=3.0)
            if status != 200:
                return None
            report = _json(body)
            if not isinstance(report, dict):
                return None
            row = _find_dashboard_service(report, TARGET_SERVICE)
            platoon_row = _find_dashboard_service(report, "platoon")
            if row is None or platoon_row is None:
                return None
            trace_joined = "\n".join(platoon_row.get("trace", {}).get("lines", []))
            if (
                row.get("healthy") is False
                and row.get("status") in {"degraded", "down"}
                and report.get("summary", {}).get("unhealthy", 0) >= 1
                and "platoon.redispatch" in trace_joined
            ):
                return report
            return None

        fault_report = _wait_until(
            _fault_dashboard,
            timeout=10.0,
            interval=0.02,
            description="nexus-ui 展示故障与重派 trace",
        )
        row = _find_dashboard_service(fault_report, TARGET_SERVICE) or {}
        html_status, html_text = _http_request(f"{nexus_url}/", timeout=3.0)
        checks.append(
            Check(
                "nexus-ui 故障可见",
                "故障期间看板显示目标异常且可看到 platoon.redispatch trace",
                html_status == 200
                and TARGET_SERVICE in html_text
                and ("故障" in html_text or "降级" in html_text)
                and "platoon.redispatch" in html_text,
                f"target_status={row.get('status')}; healthy={row.get('healthy')}; "
                f"summary_unhealthy={fault_report.get('summary', {}).get('unhealthy')}; "
                f"html={html_status}",
            )
        )

        def _terminal_task() -> dict[str, Any] | None:
            if not task_id:
                return None
            status, body = _http_request(f"{platoon_url}/tasks/{task_id}", timeout=2.0)
            if status != 200:
                return None
            snapshot = _json(body)
            if not isinstance(snapshot, dict):
                return None
            return snapshot if snapshot.get("state") in TERMINAL_STATES else None

        snapshot = _wait_until(
            _terminal_task,
            timeout=10.0,
            interval=0.01,
            description="重派任务进入终态",
        )
        result = snapshot.get("result") if isinstance(snapshot.get("result"), dict) else {}
        task_ok = snapshot.get("state") == "succeeded" and result.get("artifact") == "gint-repair"
        checks.append(
            Check(
                "重派修复",
                "platoon 重派任务执行并交付修复结果",
                task_ok,
                f"task={task_id}; state={snapshot.get('state')}; artifact={result.get('artifact')}",
            )
        )

        metrics_status, metrics_body = _http_request(f"{platoon_url}/metrics", timeout=2.0)
        metrics_payload = _json(metrics_body)
        metrics_ok = False
        tasks_metrics: dict[str, Any] = {}
        if metrics_status == 200 and isinstance(metrics_payload, dict):
            tasks_metrics = metrics_payload.get("tasks", {})
            metrics_ok = (
                tasks_metrics.get("total") == 1
                and tasks_metrics.get("non_terminal") == 0
                and tasks_metrics.get("terminal", {}).get("succeeded") == 1
            )
        checks.append(
            Check(
                "platoon 收口",
                "platoon 指标只记录一条重派任务且已成功收口",
                metrics_ok,
                f"http={metrics_status}; tasks_total={tasks_metrics.get('total')}; "
                f"non_terminal={tasks_metrics.get('non_terminal')}; "
                f"succeeded={tasks_metrics.get('terminal', {}).get('succeeded')}",
            )
        )

        target.repair()
        _wait_until(
            lambda: _http_request(f"{target.base_url}/healthz", timeout=1.0)[0] == 200,
            timeout=10.0,
            interval=0.01,
            description="目标服务恢复健康",
        )
        _, before_repair_state = _service_state(state_path, TARGET_SERVICE)
        repaired_round = int(_read_json_file(state_path).get("round", 0))

        def _recovered() -> dict[str, Any] | None:
            state, item = _service_state(state_path, TARGET_SERVICE)
            if item is None:
                return None
            if not (
                item.get("ok") is True
                and item.get("unhealthy") is False
                and item.get("consecutive_failures") == 0
                and item.get("redispatch") is None
                and int(state.get("round", 0)) >= repaired_round + 2
            ):
                return None
            return item

        recovered = _wait_until(
            _recovered,
            timeout=10.0,
            interval=0.01,
            description="watchtower 修复后连续健康探测并清零重派状态",
        )
        after_events = _read_events(events_path)
        after_redispatches = [
            event
            for event in after_events
            if event.get("kind") == "redispatch" and event.get("service") == TARGET_SERVICE
        ]
        after_ok_probes = [
            event
            for event in after_events
            if event.get("kind") == "probe"
            and event.get("service") == TARGET_SERVICE
            and event.get("ok") is True
        ]
        checks.append(
            Check(
                "修复与防重派",
                "目标恢复后失败清零且同一故障不再重复重派",
                recovered.get("ok") is True
                and recovered.get("consecutive_failures") == 0
                and len(after_redispatches) == 1
                and len(after_ok_probes) >= 2,
                f"before_redispatch={before_repair_state is not None}; "
                f"consecutive_failures={recovered.get('consecutive_failures')}; "
                f"redispatch_total={len(after_redispatches)}; ok_probes={len(after_ok_probes)}",
            )
        )

        def _healthy_dashboard() -> dict[str, Any] | None:
            status, body = _http_request(f"{nexus_url}/api/dashboard", timeout=3.0)
            if status != 200:
                return None
            report = _json(body)
            if not isinstance(report, dict):
                return None
            row = _find_dashboard_service(report, TARGET_SERVICE)
            platoon_row = _find_dashboard_service(report, "platoon")
            if row is None or platoon_row is None:
                return None
            trace_joined = "\n".join(platoon_row.get("trace", {}).get("lines", []))
            summary = report.get("summary", {})
            if (
                row.get("healthy") is True
                and row.get("status") == "ok"
                and platoon_row.get("healthy") is True
                and platoon_row.get("status") == "ok"
                and summary.get("unhealthy") == 0
                and summary.get("healthy") == summary.get("total")
                and "platoon.redispatch" in trace_joined
            ):
                return report
            return None

        healthy_report = _wait_until(
            _healthy_dashboard,
            timeout=10.0,
            interval=0.02,
            description="nexus-ui 展示修复后全健康与 trace 留存",
        )
        row = _find_dashboard_service(healthy_report, TARGET_SERVICE) or {}
        html_status, html_text = _http_request(f"{nexus_url}/", timeout=3.0)
        checks.append(
            Check(
                "nexus-ui 修复可见",
                "修复后看板全健康且 trace 仍可回溯重派事件",
                html_status == 200
                and TARGET_SERVICE in html_text
                and "正常" in html_text
                and "platoon.redispatch" in html_text,
                f"target_status={row.get('status')}; healthy={row.get('healthy')}; "
                f"summary={healthy_report.get('summary')}; html={html_status}",
            )
        )
    except Exception as exc:
        checks.append(
            Check(
                "排练失败",
                "G-INT 闭环排练未完成",
                False,
                f"{type(exc).__name__}: {exc}",
            )
        )
    finally:
        watchtower.stop()
        nexus.stop()
        target.stop()
        platoon.stop()

    return checks, components


def _sanitize(text: str, *, tmp_name: str) -> str:
    return text.replace(tmp_name, "<tmp>").replace(str(ROOT), ".")


def _escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _command_line() -> str:
    script = Path(sys.argv[0])
    shown = "scripts/gint_rehearsal.py" if script.resolve() == Path(__file__).resolve() else str(script)
    return shlex.join([Path(sys.executable).name, shown, *sys.argv[1:]])


def _render(
    checks: list[Check],
    components: dict[str, dict[str, str]],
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
    lines = [
        "# P86 · G-INT 故障注入闭环排练报告",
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
            "- 故障由排练脚本注入：目标为合同替身时 `/healthz` 模拟 503；指定真实 "
            "`--floweye` 时由脚本停止并重启目标进程。`watchtower-go` 当前没有内置故障注入命令，"
            "其被真实演练的职责是探测发现、阈值判定与调用 `POST /api/redispatch`。",
            "- 目标恢复（修复动作）同样由排练脚本执行；重派任务以组织脚本交付 `gint-repair` "
            "记录修复结果，用于验证“重派 → 修复收口 → 巡检恢复”的链路，不宣称 platoon "
            "实际操控了 floweye 进程。",
            "- 临时注册表只包含本次参与 HTTP 聚合的 platoon 与目标服务；"
            "`watchtower-go` 与 `nexus-ui` 是编排组件，不作为被探测服务写入该临时注册表。",
            "- 本轮不宣称 15 个项目全部真实联调完成，也不替代真实集群故障注入；"
            "结论仅覆盖上表标注的组件模式与本报告列出的检查项。",
            f"- 汇总：组件模式 {modes}；耗时 {time.monotonic() - started:.1f}s。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P86 G-INT 故障注入闭环排练")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT, help="Markdown 报告路径")
    parser.add_argument("--watchtower", metavar="PATH", help="watchtower-go 可执行文件")
    parser.add_argument("--nexus-ui", metavar="PATH", help="nexus-ui 可执行文件")
    parser.add_argument("--floweye", metavar="PATH", help="真实 floweye 目标可执行文件")
    parser.add_argument(
        "--contract-doubles",
        action="store_true",
        help="强制目标服务、watchtower-go 与 nexus-ui 使用合同替身",
    )
    parser.add_argument(
        "--require-real",
        action="store_true",
        help="要求 floweye、watchtower-go、nexus-ui 全部使用真实二进制",
    )
    parser.add_argument("--json", action="store_true", help="向 stdout 输出 JSON 摘要")
    args = parser.parse_args(argv)

    def resolve(explicit: str | None, names: tuple[str, ...], label: str) -> str | None:
        if explicit:
            return _resolve_binary(explicit, names, label)
        if args.contract_doubles:
            return None
        return _resolve_binary(None, names, label)

    try:
        floweye_binary = resolve(args.floweye, ("floweye",), "floweye")
        watchtower_binary = resolve(args.watchtower, ("watchtower", "watchtower-go"), "watchtower-go")
        nexus_binary = resolve(args.nexus_ui, ("nexus-ui",), "nexus-ui")
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    if args.require_real:
        missing = [
            name
            for name, value in (
                (TARGET_SERVICE, floweye_binary),
                ("watchtower-go", watchtower_binary),
                ("nexus-ui", nexus_binary),
            )
            if value is None
        ]
        if missing:
            print(
                f"错误：--require-real 需要真实可执行文件，但缺少：{', '.join(missing)}",
                file=sys.stderr,
            )
            return 1

    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="platoon-p86-gint-") as tmp_name:
        checks, components = _collect(
            Path(tmp_name),
            floweye_binary=floweye_binary,
            watchtower_binary=watchtower_binary,
            nexus_binary=nexus_binary,
        )
        report_text = _render(
            checks,
            components,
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
