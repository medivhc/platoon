"""P93 I5 八跳故障注入矩阵脚本的验收边界。

用例只通过子进程运行 ``scripts/i5_fault_matrix.py``，不 import ``platoon`` 内部模块。
默认矩阵对 quicktunnel、cake-control、tun-cake、fwdstack、certwarden、certmesh、
logboat、gopaste 八个 I5 链路跳逐一启动独立临时环境，调用
``scripts/i5_netlink_rehearsal.py --fault-hop <hop>`` 验证真实 platoon serve 重派、
故障前完成跳数、503 健康、主/修复重放/重派 trace id 分离与全链恢复。八个 I5 网络
服务跳仍全部为明确标注的合同替身，真实探针参数只向子排练透传，不替代八跳链路；
矩阵不宣称真实八项目或 15 项目全量联调完成。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "i5_fault_matrix.py"

HOPS = (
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


def _write_fake_tracekit(path: Path) -> Path:
    script = """#!{python}
import json
import sys
from pathlib import Path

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
    path.write_text(script.replace("{python}", sys.executable), encoding="utf-8")
    path.chmod(0o755)
    return path


def test_i5_fault_matrix_injects_every_hop_in_isolated_rehearsals(tmp_path: Path) -> None:
    report = tmp_path / "p93-i5-fault-matrix.md"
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
        timeout=300,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True
    assert summary["total_hops"] == 8
    assert summary["passed_hops"] == 8
    assert summary["failed_hops"] == 0
    assert summary["checks_total"] == 72
    assert summary["checks_passed"] == 72
    assert summary["checks_failed"] == 0
    assert summary["report"] == str(report)
    assert summary["components"]["platoon"] == {
        "mode": "python_subprocess",
        "detail": "python -m platoon serve (real HTTP + trace)",
    }
    assert set(summary["components"]) == {"platoon", *HOP_NAMES}
    for hop in HOP_NAMES:
        assert summary["components"][hop]["mode"] == "contract_double"
        assert summary["components"][hop]["detail"]
    assert summary["components"]["certwarden"]["mode"] == "contract_double"

    assert len(summary["hops"]) == 8
    trace_ids: set[str] = set()
    repaired_trace_ids: set[str] = set()
    for index, (row, (hop, role)) in enumerate(zip(summary["hops"], HOPS, strict=True)):
        assert row["hop"] == hop
        assert row["hop_index"] == index + 1
        assert row["role"] == role
        assert row["ok"] is True
        assert row["expected_completed"] == index
        assert row["fault_completed"] == index
        assert row["failed_hop"] == hop
        assert row["fault_health_status"] == 503
        assert row["checks_total"] == 9
        assert row["checks_passed"] == 9
        assert row["checks_failed"] == 0
        assert row["trace_id"].startswith("0x")
        assert row["repaired_trace_id"].startswith("0x")
        assert row["redispatch_trace_id"].startswith("0x")
        assert row["trace_id"] != row["repaired_trace_id"]
        assert row["task_id"]
        assert row["error"] == ""
        trace_ids.add(row["trace_id"])
        repaired_trace_ids.add(row["repaired_trace_id"])
    assert len(trace_ids) == 8
    assert len(repaired_trace_ids) == 8

    text = report.read_text(encoding="utf-8")
    for needle in (
        "# P93 · I5 八跳故障注入矩阵报告",
        "结论：**通过**（8/8 跳，72/72 项检查）",
        "## 组件模式",
        "## 故障注入矩阵",
        "trace 事件契约",
        "## 边界与未宣称项",
        "故障前完成",
        "观察 failed_hop",
        "修复重放 trace id",
        "重派 trace id / 任务",
        "quicktunnel",
        "cake-control",
        "tun-cake",
        "fwdstack",
        "certwarden",
        "certmesh",
        "logboat",
        "gopaste",
        "private-identity",
        "contract_double",
        "p93-i5-fault-matrix.md",
        "不是同时注入多故障",
        "不宣称 I5 网络全家桶已在真实八项目或 15 项目全量真实联调完成",
        "quicktunnel、certmesh、logboat、gopaste 仍处于设计阶段",
        "汇总：故障跳 8/8 通过，检查 72/72 通过、0 失败",
        "tracekit CLI 闭环",
        "本次未指定 `--tracekit`，tracekit CLI 闭环探针未运行。",
    ):
        assert needle in text

    tracekit = _write_fake_tracekit(tmp_path / "tracekit")
    tracekit_report = tmp_path / "p96-i5-tracekit-matrix.md"
    tracekit_result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--hops",
            "certmesh,gopaste",
            "--contract-doubles",
            "--tracekit",
            str(tracekit),
            "--report",
            str(tracekit_report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=240,
        check=False,
    )

    assert tracekit_result.returncode == 0, tracekit_result.stdout + tracekit_result.stderr
    tracekit_summary = json.loads(tracekit_result.stdout)
    assert tracekit_summary["ok"] is True
    assert tracekit_summary["total_hops"] == 2
    assert tracekit_summary["passed_hops"] == 2
    assert tracekit_summary["checks_total"] == 20
    assert tracekit_summary["tracekit_probe_requested"] is True
    assert tracekit_summary["tracekit_probe_ok"] is True
    assert tracekit_summary["tracekit_probe_passed_hops"] == 2
    for row, (index, hop) in zip(
        tracekit_summary["hops"],
        ((5, "certmesh"), (7, "gopaste")),
        strict=True,
    ):
        assert row["hop"] == hop
        assert row["ok"] is True
        assert row["checks_total"] == 10
        assert row["tracekit_probe"] == "real_binary"
        assert row["tracekit_probe_ok"] is True
        assert row["tracekit_version_ok"] is True
        assert row["tracekit_stats_ok"] is True
        assert row["tracekit_stats_segments"] == 9
        assert row["tracekit_stats_event_names_ok"] is True
        assert row["tracekit_trace_stats_events"] == 17
        assert row["tracekit_trace_stats_start_events"] == 8
        assert row["tracekit_trace_stats_end_events"] == 8
        assert row["tracekit_repaired_query_events"] == 16
        assert row["tracekit_repaired_query_hop_coverage"] == 8
        assert row["tracekit_main_query_events"] == 17 + 2 * index
        assert row["tracekit_main_query_start_events"] == 8 + index
        assert row["tracekit_main_query_end_events"] == 8 + index
        assert row["tracekit_main_query_failed_events"] == 1
        assert row["tracekit_fault_query_events"] == 1
        assert row["tracekit_netlink_redispatch_query_events"] == 1
        assert row["tracekit_platoon_redispatch_query_events"] == 1
        assert row["tracekit_tail_events"] == 3
        assert row["tracekit_trace_separation_ok"] is True
        assert row["tracekit_contract_gap"] == "none"
        assert row["error"] == ""

    tracekit_text = tracekit_report.read_text(encoding="utf-8")
    for needle in (
        "tracekit CLI 闭环",
        "本次 tracekit CLI 闭环 2/2 通过。",
        "9 段 stats",
        "主 query `17 + 2 * 故障跳索引` 条",
        "汇总：故障跳 2/2 通过，检查 20/20 通过、0 失败；trace 事件契约 2/2 通过；tracekit CLI 闭环 2/2 通过",
    ):
        assert needle in tracekit_text


def test_i5_fault_matrix_rejects_empty_or_unknown_hops(tmp_path: Path) -> None:
    for raw, expected in (
        (" , ", "--hops 不能为空"),
        ("not-a-hop,certmesh", "未知链路跳 not-a-hop"),
    ):
        report = tmp_path / "should-not-exist.md"
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--hops",
                raw,
                "--report",
                str(report),
            ],
            cwd=REPO,
            text=True,
            capture_output=True,
            timeout=120,
            check=False,
        )

        assert result.returncode == 1
        assert "Traceback" not in result.stderr
        assert expected in result.stderr
        assert "quicktunnel" in result.stderr
        assert "gopaste" in result.stderr
        assert not report.exists()


def test_i5_fault_matrix_reports_child_failure_without_traceback(tmp_path: Path) -> None:
    report = tmp_path / "p93-i5-fault-matrix-failed.md"
    missing = tmp_path / "missing-tracekit"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--hops",
            "certmesh",
            "--contract-doubles",
            "--tracekit",
            str(missing),
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=240,
        check=False,
    )

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is False
    assert summary["total_hops"] == 1
    assert summary["passed_hops"] == 0
    assert summary["failed_hops"] == 1
    assert summary["checks_total"] == 0
    assert summary["checks_passed"] == 0
    assert summary["checks_failed"] == 0
    assert summary["report"] == str(report)
    assert summary["components"] == {}
    row = summary["hops"][0]
    assert row["hop"] == "certmesh"
    assert row["hop_index"] == 6
    assert row["role"] == "private-identity"
    assert row["ok"] is False
    assert row["expected_completed"] == 5
    assert row["fault_completed"] == 0
    assert row["failed_hop"] == ""
    assert row["fault_health_status"] == 0
    assert row["trace_id"] == ""
    assert row["repaired_trace_id"] == ""
    assert row["redispatch_trace_id"] == ""
    assert row["task_id"] == ""
    assert "rc=1" in row["error"]
    assert "tracekit 可执行文件不存在" in row["error"]

    text = report.read_text(encoding="utf-8")
    for needle in (
        "# P93 · I5 八跳故障注入矩阵报告",
        "结论：**失败**（0/1 跳，0/0 项检查）",
        "## 失败明细",
        "certmesh",
        "tracekit 可执行文件不存在",
        "不宣称 I5 网络全家桶已在真实八项目或 15 项目全量真实联调完成",
        "汇总：故障跳 0/1 通过，检查 0/0 通过、0 失败",
    ):
        assert needle in text
