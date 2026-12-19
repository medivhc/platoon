"""P92 I5 网络全家桶链路排练脚本的验收边界。

用例只通过子进程运行 ``scripts/i5_netlink_rehearsal.py``，不 import
``platoon`` 内部模块。八个 I5 网络服务跳均为明确标注的合同替身，真实
``platoon serve`` 提供重派入口与 tracekit，可选真实 ``tun-cake netlink check``
校验注册表、Prometheus 指标与共享 trace；可选真实 ``certwarden`` /
``cake-control`` 二进制运行独立边界探针，记录健康、就绪、认证、指标表面契约
与差异；可选真实 ``fwdstack`` 二进制校验版本、平台、配置、有界生命周期与
tracekit 事件并记录缺少 HTTP 接口的契约差异；可选真实 ``tun-cake`` 数据面、
``agent-runtime`` 与 ``agent-fleet`` 二进制运行独立 HTTP/认证/指标/tracekit 边界探针并
记录与 I2 标准接口的差异；可选真实 ``tracekit`` CLI 对隔离聚合的 platoon/替身
NDJSON 段运行 ``version``/``stats``/``query``/``tail`` 闭环探针；探针均不替代八跳
合同替身。报告必须保留未宣称边界。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "i5_netlink_rehearsal.py"

HOPS = (
    "quicktunnel",
    "cake-control",
    "tun-cake",
    "fwdstack",
    "certwarden",
    "certmesh",
    "logboat",
    "gopaste",
)


def test_i5_netlink_rehearsal_contract_doubles_cover_full_chain(tmp_path: Path) -> None:
    report = tmp_path / "p87-i5-netlink-rehearsal.md"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--contract-doubles",
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True
    assert summary["total"] == 9
    assert summary["passed"] == 9
    assert summary["failed"] == 0
    assert summary["report"] == str(report)
    assert summary["chain_id"] == "i5-netlink"
    assert summary["fault_hop"] == "certmesh"
    assert summary["trace_id"].startswith("0x")
    assert summary["task_id"]
    assert summary["tun_cake_check"] == "not_run"
    assert summary["certwarden_probe"] == "not_run"
    assert summary["cake_control_probe"] == "not_run"
    assert summary["fwdstack_probe"] == "not_run"
    assert summary["tun_cake_probe"] == "not_run"
    assert summary["agent_runtime_probe"] == "not_run"
    assert summary["agent_fleet_probe"] == "not_run"
    assert summary["tracekit_probe"] == "not_run"
    assert summary["components"]["platoon"] == {
        "mode": "python_subprocess",
        "detail": "python -m platoon serve (real HTTP + trace)",
    }
    assert set(summary["components"]) == {"platoon", *HOPS}
    for hop in HOPS:
        assert summary["components"][hop]["mode"] == "contract_double"
        assert summary["components"][hop]["detail"]

    text = report.read_text(encoding="utf-8")
    for needle in (
        "# P92 · I5 网络全家桶链路排练报告",
        "结论：**通过**（9/9）",
        "--contract-doubles",
        "Prometheus",
        "tun_cake_check=not_run",
        "certwarden_probe=not_run",
        "cake_control_probe=not_run",
        "fwdstack_probe=not_run",
        "tun_cake_probe=not_run",
        "agent_runtime_probe=not_run",
        "agent_fleet_probe=not_run",
        "链路执行",
        "trace 串联",
        "故障注入",
        "platoon 重派",
        "trace 定位",
        "重派收口",
        "修复重放",
        "全链收口",
        "`contract_double`",
        "netlink.hop.start",
        "audit.fault",
        "platoon.redispatch",
        "netlink.redispatch",
        "不宣称 15 个项目全量真实联调完成",
    ):
        assert needle in text


def test_i5_netlink_rehearsal_rejects_unknown_fault_hop(tmp_path: Path) -> None:
    report = tmp_path / "should-not-exist.md"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--contract-doubles",
            "--fault-hop",
            "not-a-hop",
            "--report",
            str(report),
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert "未知故障跳" in result.stderr
    assert "quicktunnel" in result.stderr
    assert not report.exists()


def test_i5_netlink_rehearsal_rejects_missing_tun_cake_binary(tmp_path: Path) -> None:
    report = tmp_path / "should-not-exist.md"
    missing = tmp_path / "missing-tun-cake"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--contract-doubles",
            "--tun-cake",
            str(missing),
            "--report",
            str(report),
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert "tun-cake 可执行文件不存在" in result.stderr
    assert not report.exists()


def test_i5_netlink_rehearsal_require_real_rejects_missing_tun_cake(tmp_path: Path) -> None:
    report = tmp_path / "should-not-exist.md"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--contract-doubles",
            "--require-real",
            "--report",
            str(report),
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert "--require-real 需要真实 tun-cake 可执行文件" in result.stderr
    assert not report.exists()


def test_i5_netlink_rehearsal_runs_explicit_tun_cake_checker(tmp_path: Path) -> None:
    report = tmp_path / "p88-i5-tun-cake-check.md"
    fake = tmp_path / "tun-cake"
    hops_json = json.dumps(list(HOPS))
    fake.write_text(
        f"""#!{sys.executable}
import json
import sys

args = sys.argv[1:]
if (
    args[:2] != ["netlink", "check"]
    or "-registry" not in args
    or "-trace-id" not in args
    or "-json" not in args
):
    sys.exit(2)
trace_id = args[args.index("-trace-id") + 1]
print(json.dumps({{
    "chain": "i5-netlink",
    "trace_id": trace_id,
    "ok": True,
    "hops": [{{"hop": name, "ok": True}} for name in {hops_json}],
}}))
""",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--contract-doubles",
            "--tun-cake",
            str(fake),
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True
    assert summary["total"] == 9
    assert summary["passed"] == 9
    assert summary["tun_cake_check"] == "real_binary"
    assert summary["components"]["tun-cake-netlink-check"] == {
        "mode": "real_binary",
        "detail": f"{fake.resolve()} netlink check -json",
    }
    text = report.read_text(encoding="utf-8")
    assert "tun_cake_check=PASS" in text
    assert "`real_binary`" in text
    assert "真实 `tun-cake` 二进制执行的 `netlink check`" in text


def _write_fake_certwarden(path: Path) -> Path:
    script = """#!{python}
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

args = sys.argv[1:]
if len(args) != 3 or args[0] != "serve" or args[1] != "--config":
    sys.exit(2)
config = open(args[2], encoding="utf-8").read()
match = re.search(r'listen:\\s*"127\\.0\\.0\\.1:(\\d+)"', config)
if not match:
    sys.exit(3)
port = int(match.group(1))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/healthz":
            self._send(200, "text/plain; charset=utf-8", "ok\\n")
        elif path == "/readyz":
            body = (
                '{"status":"ready","checks":[{"name":"database","status":"ok"},'
                '{"name":"master_key","status":"ok"},'
                '{"name":"token_signing_key","status":"ok"}]}'
            )
            self._send(200, "application/json; charset=utf-8", body)
        elif path == "/metrics":
            body = (
                "# HELP certwarden_http_requests_total HTTP requests.\\n"
                "# TYPE certwarden_http_requests_total counter\\n"
                'certwarden_http_requests_total{code="200",method="GET"} 3\\n'
            )
            self._send(200, "text/plain; charset=utf-8", body)
        else:
            self._send(404, "application/json; charset=utf-8", '{"error":"not_found"}')

    def _send(self, status, content_type, body):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Server(ThreadingHTTPServer):
    allow_reuse_address = True


Server(("127.0.0.1", port), Handler).serve_forever()
"""
    path.write_text(script.replace("{python}", sys.executable), encoding="utf-8")
    path.chmod(0o755)
    return path


def _write_fake_cake_control(path: Path, *, require_bearer: bool = True) -> Path:
    script = """#!{python}
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

args = sys.argv[1:]
if len(args) != 2 or args[0] != "-config":
    sys.exit(2)
config = open(args[1], encoding="utf-8").read()
port = int(re.search(r'listen:\\s*"127\\.0\\.0\\.1:(\\d+)"', config).group(1))
token = re.search(r'auth_token:\\s*"([^"]+)"', config).group(1)
REQUIRE_BEARER = True


def send(handler, status, content_type, body):
    data = body.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        if REQUIRE_BEARER and self.headers.get("Authorization") != "Bearer " + token:
            send(self, 401, "application/problem+json", json.dumps({
                "type": "https://cake-control.local/errors/unauthorized",
                "title": "unauthorized",
                "status": 401,
                "code": "server.unauthorized",
                "detail": "missing or invalid bearer token",
            }))
            return
        path = self.path.split("?", 1)[0]
        if path == "/v1/healthz":
            send(self, 200, "application/json", '{"status":"ok"}')
        elif path == "/v1/version":
            send(
                self,
                200,
                "application/json",
                '{"apiVersion":"cake-control/v1","version":"0.1.0-test","commit":"test","proto":1}',
            )
        elif path == "/v1/readyz":
            send(self, 503, "application/problem+json", json.dumps({
                "type": "https://cake-control.local/errors/not-ready",
                "title": "not ready",
                "status": 503,
                "code": "server.not_ready",
                "detail": "state=pending applied=0",
                "instance": "/v1/readyz",
            }))
        elif path == "/metrics":
            send(
                self,
                200,
                "text/plain; version=0.0.4; charset=utf-8",
                "# HELP cake_control_build_info Build info.\\n"
                "# TYPE cake_control_build_info gauge\\n"
                'cake_control_build_info{version="test",commit="test"} 1\\n',
            )
        else:
            send(self, 404, "application/json", '{"error":"not_found"}')


class Server(ThreadingHTTPServer):
    allow_reuse_address = True


Server(("127.0.0.1", port), Handler).serve_forever()
"""
    if not require_bearer:
        script = script.replace("REQUIRE_BEARER = True", "REQUIRE_BEARER = False")
    path.write_text(script.replace("{python}", sys.executable), encoding="utf-8")
    path.chmod(0o755)
    return path


def test_i5_netlink_rehearsal_rejects_missing_service_probe_binaries(tmp_path: Path) -> None:
    for flag, label in (
        ("--certwarden", "certwarden 可执行文件不存在"),
        ("--cake-control", "cake-control 可执行文件不存在"),
        ("--fwdstack", "fwdstack 可执行文件不存在"),
        ("--tun-cake-probe", "tun-cake-probe 可执行文件不存在"),
        ("--agent-runtime", "agent-runtime 可执行文件不存在"),
        ("--agent-fleet", "agent-fleet 可执行文件不存在"),
        ("--tracekit", "tracekit 可执行文件不存在"),
    ):
        name = flag.lstrip("-")
        report = tmp_path / f"missing-{name}.md"
        missing = tmp_path / f"missing-{name}"
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--contract-doubles",
                flag,
                str(missing),
                "--report",
                str(report),
            ],
            cwd=REPO,
            text=True,
            capture_output=True,
            timeout=60,
            check=False,
        )

        assert result.returncode == 1
        assert "Traceback" not in result.stderr
        assert label in result.stderr
        assert not report.exists()


def test_i5_netlink_rehearsal_runs_real_service_boundary_probes(tmp_path: Path) -> None:
    report = tmp_path / "p89-i5-service-probes.md"
    certwarden = _write_fake_certwarden(tmp_path / "warden-server")
    cake_control = _write_fake_cake_control(tmp_path / "cake-control")
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--contract-doubles",
            "--certwarden",
            str(certwarden),
            "--cake-control",
            str(cake_control),
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True
    assert summary["total"] == 11
    assert summary["passed"] == 11
    assert summary["failed"] == 0
    assert summary["tun_cake_check"] == "not_run"
    assert summary["certwarden_probe"] == "real_binary"
    assert summary["cake_control_probe"] == "real_binary"
    assert summary["components"]["certwarden-probe"] == {
        "mode": "real_binary",
        "detail": f"{certwarden.resolve()} serve --config <isolated-temp>/server.yaml",
    }
    assert summary["components"]["cake-control-probe"] == {
        "mode": "real_binary",
        "detail": f"{cake_control.resolve()} -config <isolated-temp>/config.yaml",
    }
    for hop in HOPS:
        assert summary["components"][hop]["mode"] == "contract_double"
    assert summary["components"]["certwarden"]["mode"] == "contract_double"
    assert summary["components"]["cake-control"]["mode"] == "contract_double"

    text = report.read_text(encoding="utf-8")
    for needle in (
        "# P92 · I5 网络全家桶链路排练报告",
        "结论：**通过**（11/11）",
        "certwarden_probe=real_binary",
        "cake_control_probe=real_binary",
        "真实 certwarden warden-server 边界探针",
        "真实 cake-control 边界探针",
        "contract_gap=healthz-text/no-version/no-trace-tail",
        "contract_gap=v1-prefix/bearer-auth/readyz-503-before-policy/no-trace-tail",
        "`contract_double`",
        "不宣称 15 个项目全量真实联调完成",
    ):
        assert needle in text


def test_i5_netlink_rehearsal_surfaces_service_probe_failure(tmp_path: Path) -> None:
    report = tmp_path / "p89-i5-probe-failure.md"
    cake_control = _write_fake_cake_control(tmp_path / "cake-control-no-auth", require_bearer=False)
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--contract-doubles",
            "--cake-control",
            str(cake_control),
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 1, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is False
    assert summary["total"] == 10
    assert summary["passed"] == 9
    assert summary["failed"] == 1
    assert summary["cake_control_probe"] == "real_binary"
    assert summary["certwarden_probe"] == "not_run"
    text = report.read_text(encoding="utf-8")
    assert "结论：**失败**（9/10）" in text
    assert "真实 cake-control 边界探针" in text
    assert "noauth_healthz=200" in text


def _write_fake_fwdstack(path: Path, *, emit_trace: bool = True) -> Path:
    script = """#!{python}
import json
import sys
from pathlib import Path

args = sys.argv[1:]
if args == ["-version"]:
    print("fwdstack 0.7.0-test (commit test, built test)")
    sys.exit(0)
if args == ["-platform-info"]:
    print("goos=linux")
    print("goarch=amd64")
    print("cgo=false")
    print("tun_backend=Linux TUN (/dev/net/tun)")
    print("vnet_hdr=false")
    print("privileges=creating/configuring TUN requires root or CAP_NET_ADMIN")
    print("config_dir=/tmp/fwdstack-config")
    print("state_dir=/tmp/fwdstack-state")
    print("shutdown_signals=interrupt,terminated")
    sys.exit(0)
if "-config" not in args:
    if "-listen" in args:
        print("flag provided but not defined: -listen", file=sys.stderr)
        sys.exit(2)
    print("usage: fwdstack -config <file>", file=sys.stderr)
    sys.exit(2)
config_path = Path(args[args.index("-config") + 1])
config = config_path.read_text(encoding="utf-8")
if "-check-config" in args:
    print(f"fwdstack: configuration OK ({config_path})")
    sys.exit(0)
if "-print-config" in args:
    print("log_level: info")
    print("trace: true")
    for line in config.splitlines():
        if line.startswith("trace_path:"):
            print(line)
    sys.exit(0)
if "-run-for" in args:
    trace_line = [line for line in config.splitlines() if line.startswith("trace_path:")][0]
    trace_path = Path(json.loads(trace_line.split(":", 1)[1].strip()))
    if {emit_trace}:
        trace_path.parent.mkdir(parents=True, exist_ok=True)
        trace_id = "0x1234567890abcdef"
        events = [
            {"v": 1, "ts": "2026-12-19T00:00:00Z", "level": "info", "trace": trace_id,
              "span": "0x1", "parent": "0", "event": "dataplane.start",
              "kv": {"pid": 1, "ifaces": 0, "routes": 0, "forwarding": "udp"}},
            {"v": 1, "ts": "2026-12-19T00:00:00Z", "level": "info", "trace": trace_id,
              "span": "0x1", "parent": "0", "event": "dataplane.stop",
              "kv": {"reason": "run_for_elapsed", "uptime_ms": 1, "ifaces": 0, "routes": 0}},
        ]
        trace_path.write_text(
            "\\n".join(json.dumps(item) for item in events) + "\\n",
            encoding="utf-8",
        )
    print("fwdstack: data plane started (pid=1, ifaces=0, routes=0, trace=./trace.ndjson, forwarding=udp)")
    print("fwdstack: data plane stopped (run_for_elapsed)")
    sys.exit(0)
print("flag provided but not defined: -listen", file=sys.stderr)
sys.exit(2)
"""
    script = script.replace("{python}", sys.executable).replace(
        "{emit_trace}", "True" if emit_trace else "False"
    )
    path.write_text(script, encoding="utf-8")
    path.chmod(0o755)
    return path


def test_i5_netlink_rehearsal_runs_fwdstack_boundary_probe(tmp_path: Path) -> None:
    report = tmp_path / "p90-i5-fwdstack-probe.md"
    fwdstack = _write_fake_fwdstack(tmp_path / "fwdstack")
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--contract-doubles",
            "--fwdstack",
            str(fwdstack),
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True
    assert summary["total"] == 10
    assert summary["passed"] == 10
    assert summary["failed"] == 0
    assert summary["fwdstack_probe"] == "real_binary"
    assert summary["certwarden_probe"] == "not_run"
    assert summary["cake_control_probe"] == "not_run"
    assert summary["components"]["fwdstack-probe"] == {
        "mode": "real_binary",
        "detail": (
            f"{fwdstack.resolve()} -version/-platform-info/-check-config/-run-for "
            "<isolated-temp>/fwdstack.yaml"
        ),
    }
    for hop in HOPS:
        assert summary["components"][hop]["mode"] == "contract_double"
    assert summary["components"]["fwdstack"]["mode"] == "contract_double"

    text = report.read_text(encoding="utf-8")
    for needle in (
        "# P92 · I5 网络全家桶链路排练报告",
        "结论：**通过**（10/10）",
        "fwdstack_probe=real_binary",
        "真实 fwdstack 数据面边界探针",
        "version=fwdstack 0.7.0-test (commit test, built test)",
        "check_config=ok",
        "print_config=ok",
        "run_for=0",
        "trace_events=2",
        "http_surface=none",
        "contract_gap=no-http-surface/no-prometheus-metrics/no-trace-tail",
        "`contract_double`",
        "不宣称 15 个项目全量真实联调完成",
    ):
        assert needle in text


def test_i5_netlink_rehearsal_surfaces_fwdstack_probe_failure(tmp_path: Path) -> None:
    report = tmp_path / "p90-i5-fwdstack-failure.md"
    fwdstack = _write_fake_fwdstack(tmp_path / "fwdstack-no-trace", emit_trace=False)
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--contract-doubles",
            "--fwdstack",
            str(fwdstack),
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 1, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is False
    assert summary["total"] == 10
    assert summary["passed"] == 9
    assert summary["failed"] == 1
    assert summary["fwdstack_probe"] == "real_binary"
    text = report.read_text(encoding="utf-8")
    assert "结论：**失败**（9/10）" in text
    assert "真实 fwdstack 数据面边界探针" in text
    assert "trace_events=0" in text
    assert "trace=-" in text


def _write_fake_tun_cake_probe(path: Path, *, emit_trace: bool = True) -> Path:
    script = """#!{python}
import json
import re
import signal
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

args = sys.argv[1:]


def stop(*_args):
    raise SystemExit(0)


signal.signal(signal.SIGTERM, stop)
if args == ["version"]:
    print("0.7.0-test")
    sys.exit(0)
if "-run" not in args:
    print("tun-cake configuration: rate=100000000 flow=triple")
    sys.exit(0)
metrics = args[args.index("-metrics-listen") + 1]
port = int(metrics.rsplit(":", 1)[1])
trace_dir = Path(args[args.index("-trace-dir") + 1])
trace_id = args[args.index("-trace-id") + 1]
chain_id = args[args.index("-chain-id") + 1]
EMIT_TRACE = {emit_trace}
if EMIT_TRACE:
    trace_dir.mkdir(parents=True, exist_ok=True)
    events = [
        {
            "v": 1,
            "trace": trace_id,
            "event": "session.start",
            "kv": {"service": "tun-cake", "chain_id": chain_id},
        },
        {
            "v": 1,
            "trace": trace_id,
            "event": "session.stop",
            "kv": {"service": "tun-cake"},
        },
    ]
    (trace_dir / "tracekit-fake-000000.ndjson").write_text(
        "\\n".join(json.dumps(event) for event in events) + "\\n", encoding="utf-8"
    )


def send(handler, status, content_type, body):
    data = body.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/healthz":
            send(self, 200, "application/json", json.dumps({"ok": True, "status": "ready"}))
        elif path == "/metrics":
            body = (
                "# TYPE tun_cake_build_info gauge\\n"
                "tun_cake_build_info{version=\\"0.7.0-test\\"} 1\\n"
                "# TYPE tun_cake_up gauge\\n"
                "tun_cake_up 1\\n"
            )
            send(self, 200, "text/plain; version=0.0.4", body)
        elif path == "/status":
            send(self, 200, "application/json", json.dumps({"version": "0.7.0-test"}))
        elif path == "/version":
            send(
                self,
                200,
                "application/json",
                json.dumps({"service": "tun-cake", "version": "0.7.0-test"}),
            )
        else:
            send(self, 404, "text/plain", "404 page not found")


class Server(ThreadingHTTPServer):
    allow_reuse_address = True


Server(("127.0.0.1", port), Handler).serve_forever()
"""
    script = script.replace("{python}", sys.executable).replace(
        "{emit_trace}", "True" if emit_trace else "False"
    )
    path.write_text(script, encoding="utf-8")
    path.chmod(0o755)
    return path


def _write_fake_agent_runtime_probe(path: Path, *, emit_trace: bool = True) -> Path:
    script = """#!{python}
import json
import os
import signal
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

args = sys.argv[1:]
VERSION = "0.9.0-test"
TRACE_ID = "0x1234567890abcdef"


def stop(*_args):
    raise SystemExit(0)


signal.signal(signal.SIGTERM, stop)
if args == ["version"]:
    print(VERSION)
    sys.exit(0)
if args[:1] == ["doctor"]:
    print("doctor: all required checks passed")
    sys.exit(0)
if args[:1] != ["serve"]:
    sys.exit(2)
config = json.loads(Path(args[args.index("--config") + 1]).read_text(encoding="utf-8"))
port = int(config["listen"].rsplit(":", 1)[1])
data_dir = Path(config["data_dir"])
data_dir.mkdir(parents=True, exist_ok=True)
token = "a" * 64
token_path = data_dir / "api-token"
token_path.write_text(token + "\\n", encoding="utf-8")
os.chmod(token_path, 0o600)
trace_dir = Path(os.environ["PLTN_TRACE_DIR"])
EMIT_TRACE = {emit_trace}
trace_events = []
if EMIT_TRACE:
    trace_dir.mkdir(parents=True, exist_ok=True)
    trace_events = [
        {
            "v": 1,
            "trace": TRACE_ID,
            "event": "process.start",
            "kv": {"command": "serve"},
        },
        {
            "v": 1,
            "trace": TRACE_ID,
            "event": "api.request",
            "kv": {"path": "/v1/healthz"},
        },
        {
            "v": 1,
            "trace": TRACE_ID,
            "event": "process.stop",
            "kv": {"command": "serve"},
        },
    ]
    (trace_dir / "tracekit-fake-000000.ndjson").write_text(
        "\\n".join(json.dumps(event) for event in trace_events) + "\\n", encoding="utf-8"
    )


def send(handler, status, content_type, body):
    data = body.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def authorized(handler):
    return handler.headers.get("Authorization") == "Bearer " + token


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path == "/healthz":
            send(
                self,
                200,
                "application/json",
                json.dumps({"ok": True, "status": "ok", "version": VERSION}),
            )
        elif path == "/version":
            send(self, 200, "application/json", json.dumps({"version": VERSION}))
        elif path == "/metrics":
            if "format=json" in query:
                send(
                    self,
                    200,
                    "application/json",
                    json.dumps({"ok": True, "status": "ok", "requests_total": 3}),
                )
            else:
                body = (
                    "# TYPE agent_runtime_api_requests_total counter\\n"
                    "agent_runtime_api_requests_total 3\\n"
                )
                send(self, 200, "text/plain; version=0.0.4", body)
        elif path == "/v1/healthz":
            if not authorized(self):
                send(
                    self,
                    401,
                    "application/json",
                    json.dumps({"error": {"code": "unauthorized"}}),
                )
            else:
                send(self, 200, "application/json", json.dumps({"status": "ok"}))
        elif path == "/v1/version":
            if not authorized(self):
                send(
                    self,
                    401,
                    "application/json",
                    json.dumps({"error": {"code": "unauthorized"}}),
                )
            else:
                send(
                    self,
                    200,
                    "application/json",
                    json.dumps({"version": VERSION, "schema_version": 1}),
                )
        elif path == "/api/trace/tail":
            body = "\\n".join(json.dumps(event) for event in trace_events)
            send(self, 200, "text/plain", body)
        else:
            send(self, 404, "application/json", json.dumps({"error": "not_found"}))


class Server(ThreadingHTTPServer):
    allow_reuse_address = True


Server(("127.0.0.1", port), Handler).serve_forever()
"""
    script = script.replace("{python}", sys.executable).replace(
        "{emit_trace}", "True" if emit_trace else "False"
    )
    path.write_text(script, encoding="utf-8")
    path.chmod(0o755)
    return path


def _write_fake_agent_fleet_probe(path: Path, *, protect_metrics: bool = True) -> Path:
    script = """#!{python}
import json
import os
import signal
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

args = sys.argv[1:]
VERSION = "0.9.0-test"
PROTECT_METRICS = {protect_metrics}


def stop(*_args):
    raise SystemExit(0)


signal.signal(signal.SIGTERM, stop)
if args == ["version"]:
    print("agent-fleet 0.9.0-test (commit test, built test)")
    sys.exit(0)
if args[:1] == ["doctor"]:
    print("config: ok\\ndoctor: ok")
    sys.exit(0)
if args[:1] != ["coord"]:
    sys.exit(2)
config = json.loads(Path(args[args.index("--config") + 1]).read_text(encoding="utf-8"))
port = int(config["listen"].rsplit(":", 1)[1])
data_dir = Path(config["data_dir"])
data_dir.mkdir(parents=True, exist_ok=True)
token_path = Path(config["api_token_file"])
token = "b" * 64
token_path.write_text(token + "\\n", encoding="utf-8")
os.chmod(token_path, 0o600)


def send(handler, status, content_type, body):
    data = body.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def authorized(handler):
    return handler.headers.get("Authorization") == "Bearer " + token


def unauthorized(handler):
    send(
        handler,
        401,
        "application/json",
        json.dumps({"error": {"code": "unauthorized"}}),
    )


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/v1/healthz":
            send(
                self,
                200,
                "application/json",
                json.dumps({"nodes": {}, "queue": {"queued": 0}, "status": "ok"}),
            )
        elif path == "/v1/version":
            send(self, 200, "application/json", json.dumps({"version": VERSION}))
        elif path == "/v1/nodes":
            if not authorized(self):
                unauthorized(self)
            else:
                send(self, 200, "application/json", json.dumps({"nodes": []}))
        elif path == "/v1/metrics":
            if PROTECT_METRICS and not authorized(self):
                unauthorized(self)
            else:
                body = (
                    "# TYPE fleet_queue_depth gauge\\n"
                    "fleet_queue_depth 0\\n"
                )
                send(self, 200, "text/plain; version=0.0.4", body)
        else:
            send(self, 404, "application/json", json.dumps({"error": "not_found"}))


class Server(ThreadingHTTPServer):
    allow_reuse_address = True


Server(("127.0.0.1", port), Handler).serve_forever()
"""
    script = script.replace("{python}", sys.executable).replace(
        "{protect_metrics}", "True" if protect_metrics else "False"
    )
    path.write_text(script, encoding="utf-8")
    path.chmod(0o755)
    return path


def test_i5_netlink_rehearsal_runs_p91_boundary_probes(tmp_path: Path) -> None:
    report = tmp_path / "p91-i5-boundary-probes.md"
    tun_cake = _write_fake_tun_cake_probe(tmp_path / "tun-cake")
    runtime = _write_fake_agent_runtime_probe(tmp_path / "agent-runtime")
    fleet = _write_fake_agent_fleet_probe(tmp_path / "agent-fleet")
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--contract-doubles",
            "--tun-cake-probe",
            str(tun_cake),
            "--agent-runtime",
            str(runtime),
            "--agent-fleet",
            str(fleet),
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True
    assert summary["total"] == 12
    assert summary["passed"] == 12
    assert summary["failed"] == 0
    assert summary["tun_cake_probe"] == "real_binary"
    assert summary["agent_runtime_probe"] == "real_binary"
    assert summary["agent_fleet_probe"] == "real_binary"
    assert summary["components"]["tun-cake-probe"]["mode"] == "real_binary"
    assert summary["components"]["agent-runtime-probe"]["mode"] == "real_binary"
    assert summary["components"]["agent-fleet-probe"]["mode"] == "real_binary"
    for hop in HOPS:
        assert summary["components"][hop]["mode"] == "contract_double"
    assert summary["components"]["tun-cake"]["mode"] == "contract_double"
    assert summary["components"]["fwdstack"]["mode"] == "contract_double"

    text = report.read_text(encoding="utf-8")
    for needle in (
        "# P92 · I5 网络全家桶链路排练报告",
        "结论：**通过**（12/12）",
        "tun_cake_probe=real_binary",
        "agent_runtime_probe=real_binary",
        "agent_fleet_probe=real_binary",
        "真实 tun-cake 数据面边界探针",
        "真实 agent-runtime 边界探针",
        "真实 agent-fleet 边界探针",
        "contract_gap=no-trace-tail",
        "contract_gap=v1-prefix/metrics-auth/no-trace-tail",
        "`contract_double`",
        "不宣称 15 个项目全量真实联调完成",
    ):
        assert needle in text


def test_i5_netlink_rehearsal_surfaces_p91_boundary_probe_failures(tmp_path: Path) -> None:
    report = tmp_path / "p91-i5-boundary-failure.md"
    runtime = _write_fake_agent_runtime_probe(tmp_path / "agent-runtime-no-trace", emit_trace=False)
    fleet = _write_fake_agent_fleet_probe(tmp_path / "agent-fleet-open-metrics", protect_metrics=False)
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--contract-doubles",
            "--agent-runtime",
            str(runtime),
            "--agent-fleet",
            str(fleet),
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 1, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is False
    assert summary["total"] == 11
    assert summary["passed"] == 9
    assert summary["failed"] == 2
    assert summary["tun_cake_probe"] == "not_run"
    assert summary["agent_runtime_probe"] == "real_binary"
    assert summary["agent_fleet_probe"] == "real_binary"
    text = report.read_text(encoding="utf-8")
    assert "结论：**失败**（9/11）" in text
    assert "真实 agent-runtime 边界探针" in text
    assert "真实 agent-fleet 边界探针" in text
    assert "metrics_noauth=200" in text


def _write_fake_tracekit(path: Path, *, drop_hops: bool = False) -> Path:
    script = """#!{python}
import json
import sys
from pathlib import Path

DROP_HOPS = {drop_hops}
args = sys.argv[1:]
if args == ["version"]:
    print("tracekit fake-0.5.0")
    sys.exit(0)
if not args:
    sys.exit(2)
command = args[0]
rest = args[1:]


def value(flag, default=None):
    if flag in rest:
        index = rest.index(flag)
        if index + 1 < len(rest):
            return rest[index + 1]
    return default


source = value("--dir")
if not source:
    sys.exit(2)
files = sorted(Path(source).glob("*.ndjson"))
events = []
for path in files:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            events.append(json.loads(line))


def parse_id(raw):
    text = str(raw or "").strip()
    if not text:
        return 0
    return int(text, 16) if text.lower().startswith("0x") else int(text, 10)


trace = value("--trace")
if trace:
    target = parse_id(trace)
    events = [event for event in events if parse_id(event.get("trace")) == target]
event_filter = value("--event")
if event_filter:
    if event_filter.endswith("*"):
        prefix = event_filter[:-1]
        events = [event for event in events if str(event.get("event", "")).startswith(prefix)]
    else:
        events = [event for event in events if event.get("event") == event_filter]
if DROP_HOPS and command == "query" and event_filter == "netlink.hop.*":
    events = [event for event in events if (event.get("kv") or {}).get("hop") != "gopaste"]
if command == "stats":
    counts = {}
    for event in events:
        name = str(event.get("event", ""))
        counts[name] = counts.get(name, 0) + 1
    print(json.dumps({"segments": len(files), "events": len(events), "events_by_name": counts}))
elif command in ("query", "tail"):
    if command == "tail":
        n = int(value("-n", "10"))
        events = events[-n:] if n > 0 else []
    for event in events:
        item = dict(event)
        item.setdefault("span", "0")
        item.setdefault("parent", "0")
        print(json.dumps(item))
else:
    sys.exit(2)
"""
    script = script.replace("{python}", sys.executable).replace(
        "{drop_hops}", "True" if drop_hops else "False"
    )
    path.write_text(script, encoding="utf-8")
    path.chmod(0o755)
    return path


def test_i5_netlink_rehearsal_runs_p92_tracekit_probe(tmp_path: Path) -> None:
    report = tmp_path / "p92-i5-tracekit-probe.md"
    tracekit = _write_fake_tracekit(tmp_path / "tracekit")
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--contract-doubles",
            "--tracekit",
            str(tracekit),
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True
    assert summary["total"] == 10
    assert summary["passed"] == 10
    assert summary["failed"] == 0
    assert summary["tracekit_probe"] == "real_binary"
    assert summary["tracekit_probe_ok"] is True
    evidence = summary["tracekit_evidence"]
    assert evidence["ok"] is True
    assert evidence["version_ok"] is True
    assert evidence["stats_ok"] is True
    assert evidence["stats_segments"] == 9
    assert evidence["stats_event_names_ok"] is True
    assert evidence["trace_stats_ok"] is True
    assert evidence["trace_stats_events"] == 17
    assert evidence["trace_stats_start_events"] == 8
    assert evidence["trace_stats_end_events"] == 8
    assert evidence["repaired_query_ok"] is True
    assert evidence["repaired_query_events"] == 16
    assert evidence["repaired_query_start_events"] == 8
    assert evidence["repaired_query_end_events"] == 8
    assert evidence["repaired_query_hop_coverage"] == 8
    assert evidence["main_query_ok"] is True
    assert evidence["main_query_events"] == 27
    assert evidence["main_query_start_events"] == 13
    assert evidence["main_query_end_events"] == 13
    assert evidence["main_query_failed_events"] == 1
    assert evidence["fault_query_ok"] is True
    assert evidence["fault_query_events"] == 1
    assert evidence["netlink_redispatch_query_ok"] is True
    assert evidence["netlink_redispatch_query_events"] == 1
    assert evidence["platoon_redispatch_query_ok"] is True
    assert evidence["platoon_redispatch_query_events"] == 1
    assert evidence["trace_separation_ok"] is True
    assert evidence["tail_ok"] is True
    assert evidence["tail_events"] == 3
    assert evidence["contract_gap"] == "none"
    assert summary["components"]["tracekit-probe"] == {
        "mode": "real_binary",
        "detail": (
            f"{tracekit.resolve()} version/stats/query/tail --dir <isolated-temp>/tracekit-probe/segments"
        ),
    }
    for hop in HOPS:
        assert summary["components"][hop]["mode"] == "contract_double"

    text = report.read_text(encoding="utf-8")
    for needle in (
        "# P92 · I5 网络全家桶链路排练报告",
        "结论：**通过**（10/10）",
        "tracekit_probe=real_binary",
        "真实 `tracekit` CLI 闭环探针",
        "version=tracekit fake-0.5.0",
        "stats=segments=9,events=",
        "trace_stats=events=17,hops=8/8",
        "query_hops=16",
        "query_hop_coverage=8/8",
        "query_fault=1",
        "query_netlink=1",
        "query_platoon=1",
        "tail=3",
        "contract_gap=none",
        "真实 tracekit CLI 探针证据：ok=yes",
        "trace_stats_events=17",
        "trace_stats_hops=8/8",
        "repaired_query=16",
        "repaired_hops=8/8",
        "main_query=27",
        "main_start_end_failed=13/13/1",
        "fault_query=1",
        "netlink_redispatch_query=1",
        "platoon_redispatch_query=1",
        "`contract_double`",
        "不宣称 15 个项目全量真实联调完成",
    ):
        assert needle in text


def test_i5_netlink_rehearsal_surfaces_p92_tracekit_probe_failure(tmp_path: Path) -> None:
    report = tmp_path / "p92-i5-tracekit-failure.md"
    tracekit = _write_fake_tracekit(tmp_path / "tracekit-drop-hop", drop_hops=True)
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--contract-doubles",
            "--tracekit",
            str(tracekit),
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 1, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is False
    assert summary["total"] == 10
    assert summary["passed"] == 9
    assert summary["failed"] == 1
    assert summary["tracekit_probe"] == "real_binary"
    assert summary["tracekit_probe_ok"] is False
    evidence = summary["tracekit_evidence"]
    assert evidence["ok"] is False
    assert evidence["repaired_query_ok"] is False
    assert evidence["repaired_query_events"] == 14
    assert evidence["repaired_query_hop_coverage"] == 7
    assert evidence["main_query_events"] == 25
    assert evidence["main_query_failed_events"] == 1
    assert evidence["tail_ok"] is True
    assert evidence["tail_events"] == 3
    assert evidence["contract_gap"] == "probe-failed"
    text = report.read_text(encoding="utf-8")
    assert "结论：**失败**（9/10）" in text
    assert "真实 `tracekit` CLI 闭环探针" in text
    assert "query_hops=14" in text
    assert "query_hop_coverage=7/8" in text
    assert "真实 tracekit CLI 探针证据：ok=no" in text
    assert "repaired_query=14" in text
    assert "repaired_hops=7/8" in text
    assert "contract_gap=probe-failed" in text
