"""P95 I5 三 trace NDJSON 事件契约与 P94 故障 trace 边界验收边界。

用例只通过子进程执行 ``scripts/i5_netlink_rehearsal.py`` /
``scripts/i5_fault_matrix.py``，不 import ``platoon`` 内部模块。P94 在 P93 八跳故障
矩阵基础上逐跳核对主 trace 的故障边界（故障前跳双份 start/end、故障跳仅 1 条
status=503 的 ``netlink.hop.failed`` 且无后续跳事件）、``audit.fault`` 与
``netlink.redispatch`` 归属主 trace、修复重放 trace 独立包含 8 跳 start/end 且无
failed，以及 ``platoon.redispatch`` 归属第 3 个独立重派 trace。P95 追加核对三类
trace 的 tracekit NDJSON 记录字段（v/ts/level/trace/event/kv）、逐跳事件序列、完整
事件集合与主 trace 22..37 条事件计数，并由矩阵逐跳校验 ``trace_contract``。八个
I5 链路服务仍全部为明确标注的合同替身，不宣称真实八项目或 15 项目全量联调完成。
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REHEARSAL = REPO / "scripts" / "i5_netlink_rehearsal.py"
MATRIX = REPO / "scripts" / "i5_fault_matrix.py"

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


def test_i5_fault_matrix_validates_trace_boundary_for_every_hop(tmp_path: Path) -> None:
    report = tmp_path / "p94-i5-trace-boundary.md"
    result = subprocess.run(
        [
            sys.executable,
            str(MATRIX),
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
    assert summary["trace_boundary_ok"] is True
    assert summary["trace_boundary_passed_hops"] == 8
    assert summary["trace_contract_ok"] is True
    assert summary["trace_contract_passed_hops"] == 8
    assert summary["checks_total"] == 72
    assert summary["checks_passed"] == 72

    for index, (row, (hop, _role)) in enumerate(zip(summary["hops"], HOPS, strict=True)):
        assert row["hop"] == hop
        assert row["ok"] is True
        assert row["trace_boundary_ok"] is True
        assert row["main_trace_hop_events"] == 17 + 2 * index
        assert row["main_trace_failed_events"] == 1
        assert row["main_audit_fault_events"] == 1
        assert row["main_netlink_redispatch_events"] == 1
        assert row["repaired_trace_hop_events"] == 16
        assert row["repaired_trace_failed_events"] == 0
        assert row["repaired_audit_chain_events"] == 1
        assert row["redispatch_trace_events"] == 1
        assert len({row["trace_id"], row["repaired_trace_id"], row["redispatch_trace_id"]}) == 3
        extra_chain = 1 if index > HOP_NAMES.index("logboat") else 0
        assert row["trace_contract_ok"] is True
        assert row["main_trace_total_events"] == 22 + 2 * index + extra_chain
        assert row["repaired_trace_total_events"] == 17
        assert row["main_contract_hop_start_events"] == 8 + index
        assert row["main_contract_hop_end_events"] == 8 + index
        assert row["main_contract_hop_failed_events"] == 1
        assert row["main_contract_audit_chain_events"] == 1 + extra_chain
        assert row["main_contract_fault_injected_events"] == 1
        assert row["main_contract_fault_repaired_events"] == 1
        assert row["repaired_contract_hop_start_events"] == 8
        assert row["repaired_contract_hop_end_events"] == 8
        assert row["repaired_contract_hop_failed_events"] == 0
        assert row["repaired_contract_audit_chain_events"] == 1
        assert row["platoon_contract_redispatch_events"] == 1
        assert row["trace_contract_schema_ok"] is True
        assert row["trace_contract_sequence_ok"] is True
        assert row["trace_contract_event_set_ok"] is True
        assert row["trace_contract_schema_errors"] == 0
        assert row["trace_contract_sequence_errors"] == 0
        assert row["trace_contract_event_count_errors"] == 0
        assert row["error"] == ""

    text = report.read_text(encoding="utf-8")
    for needle in (
        "# P93 · I5 八跳故障注入矩阵报告",
        "结论：**通过**（8/8 跳，72/72 项检查）",
        "主 trace 事件",
        "修复 trace 事件",
        "trace 事件契约",
        "主/修复/重派 trace 边界隔离",
        "trace 边界（主/修复/重派 trace 边界隔离）：主 trace 只在初始八跳与故障尝试中",
        "status=503 的 `netlink.hop.failed`",
        "修复重放 trace 独立记录 8 跳各 1 次 start/end、0 条 failed",
        "trace 边界 8/8 通过。",
        "trace 事件契约 8/8 通过。",
        "不宣称 I5 网络全家桶已在真实八项目或 15 项目全量真实联调完成",
    ):
        assert needle in text


def test_i5_rehearsal_exposes_trace_boundary_evidence(tmp_path: Path) -> None:
    report = tmp_path / "p94-i5-trace-boundary-rehearsal.md"
    result = subprocess.run(
        [
            sys.executable,
            str(REHEARSAL),
            "--contract-doubles",
            "--fault-hop",
            "quicktunnel",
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

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True
    assert summary["total"] == 9
    assert summary["passed"] == 9
    assert summary["trace_boundary_ok"] is True
    assert summary["trace_contract_ok"] is True
    boundary = summary["trace_boundary"]
    contract = summary["trace_contract"]
    assert boundary["ok"] is True
    assert boundary["fault_hop"] == "quicktunnel"
    assert boundary["main_trace_id"] == summary["trace_id"]
    assert boundary["repaired_trace_id"] == summary["repaired_trace_id"]
    assert boundary["redispatch_trace_id"] == summary["redispatch_trace_id"]
    assert boundary["main_hop_events"] == 17
    assert boundary["main_start_events"] == 8
    assert boundary["main_end_events"] == 8
    assert boundary["main_failed_events"] == 1
    assert boundary["main_audit_fault_events"] == 1
    assert boundary["main_netlink_redispatch_events"] == 1
    assert boundary["repaired_hop_events"] == 16
    assert boundary["repaired_start_events"] == 8
    assert boundary["repaired_end_events"] == 8
    assert boundary["repaired_failed_events"] == 0
    assert boundary["repaired_audit_chain_events"] == 1
    assert boundary["redispatch_trace_events"] == 1
    assert boundary["trace_separation"] is True
    assert contract["ok"] is True
    assert contract["fault_hop"] == "quicktunnel"
    assert contract["main_trace_id"] == summary["trace_id"]
    assert contract["repaired_trace_id"] == summary["repaired_trace_id"]
    assert contract["redispatch_trace_id"] == summary["redispatch_trace_id"]
    assert contract["main_events"] == 22
    assert contract["repaired_events"] == 17
    assert contract["main_hop_start_events"] == 8
    assert contract["main_hop_end_events"] == 8
    assert contract["main_hop_failed_events"] == 1
    assert contract["main_audit_chain_events"] == 1
    assert contract["main_fault_injected_events"] == 1
    assert contract["main_fault_repaired_events"] == 1
    assert contract["main_audit_fault_events"] == 1
    assert contract["main_netlink_redispatch_events"] == 1
    assert contract["repaired_hop_start_events"] == 8
    assert contract["repaired_hop_end_events"] == 8
    assert contract["repaired_hop_failed_events"] == 0
    assert contract["repaired_audit_chain_events"] == 1
    assert contract["platoon_redispatch_events"] == 1
    assert contract["schema_ok"] is True
    assert contract["sequence_ok"] is True
    assert contract["event_set_ok"] is True
    assert contract["record_schema_ok"] is True
    assert contract["hop_schema_ok"] is True
    assert contract["auxiliary_schema_ok"] is True
    assert contract["platoon_redispatch_schema_ok"] is True
    assert contract["main_sequence_ok"] is True
    assert contract["repaired_sequence_ok"] is True
    assert contract["schema_errors"] == 0
    assert contract["sequence_errors"] == 0
    assert contract["event_count_errors"] == 0
    assert contract["errors"] == []

    text = report.read_text(encoding="utf-8")
    for needle in (
        "故障 trace 边界：ok=yes；main_hops=17；main_failed=1；",
        "repaired_hops=16；repaired_failed=0；repaired_audit_chain=1；"
        "redispatch_trace_events=1；trace_separation=yes",
        "主/修复/重派 trace 边界隔离",
        "故障 trace 事件契约：ok=yes；main_events=22；repaired_events=17；",
        "main_hop_start=8；main_hop_end=8；main_hop_failed=1；main_audit_chain=1；"
        "main_fault_injected=1；main_fault_repaired=1；repaired_audit_chain=1；"
        "platoon_redispatch=1；schema_errors=0；sequence_errors=0；event_count_errors=0",
    ):
        assert needle in text


def test_i5_fault_matrix_rejects_rehearsal_with_bad_trace_boundary(tmp_path: Path) -> None:
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    matrix = scripts / "i5_fault_matrix.py"
    shutil.copy2(MATRIX, matrix)
    fake = scripts / "i5_netlink_rehearsal.py"
    fake.write_text(
        f"""#!{sys.executable}
import json
import sys
from pathlib import Path

hop = sys.argv[sys.argv.index("--fault-hop") + 1]
names = {list(HOP_NAMES)!r}
index = names.index(hop)
print(json.dumps({{
    "ok": True,
    "total": 9,
    "passed": 9,
    "failed": 0,
    "trace_id": "0x1111111111111111",
    "repaired_trace_id": "0x2222222222222222",
    "redispatch_trace_id": "0x3333333333333333",
    "fault_hop": hop,
    "failed_hop": hop,
    "fault_completed": index,
    "fault_health_status": 503,
    "task_id": "t1",
    "components": {{}},
    "trace_boundary": {{
        "ok": False,
        "fault_hop": hop,
        "main_trace_id": "0x1111111111111111",
        "repaired_trace_id": "0x2222222222222222",
        "redispatch_trace_id": "0x3333333333333333",
        "main_hop_events": 99,
        "main_failed_events": 0,
        "main_audit_fault_events": 0,
        "main_netlink_redispatch_events": 0,
        "repaired_hop_events": 0,
        "repaired_failed_events": 0,
        "repaired_audit_chain_events": 0,
        "redispatch_trace_events": 0,
        "trace_separation": False,
    }},
    "trace_contract": {{
        "ok": False,
        "fault_hop": hop,
        "main_trace_id": "0x1111111111111111",
        "repaired_trace_id": "0x2222222222222222",
        "redispatch_trace_id": "0x3333333333333333",
        "main_events": 1,
        "repaired_events": 1,
        "main_hop_start_events": 0,
        "main_hop_end_events": 0,
        "main_hop_failed_events": 0,
        "main_audit_chain_events": 0,
        "main_fault_injected_events": 0,
        "main_fault_repaired_events": 0,
        "repaired_hop_start_events": 0,
        "repaired_hop_end_events": 0,
        "repaired_hop_failed_events": 1,
        "repaired_audit_chain_events": 0,
        "platoon_redispatch_events": 0,
        "schema_ok": False,
        "sequence_ok": False,
        "event_set_ok": False,
        "schema_errors": 3,
        "sequence_errors": 2,
        "event_count_errors": 1,
    }},
    "tracekit_probe": "real_binary",
    "tracekit_evidence": {{
        "ok": False,
        "fault_hop": hop,
        "trace_id": "0x1111111111111111",
        "repaired_trace_id": "0x2222222222222222",
        "redispatch_trace_id": "0x3333333333333333",
        "version": "",
        "version_ok": False,
        "stats_ok": False,
        "stats_segments": 1,
        "stats_events": 1,
        "stats_event_names_ok": False,
        "trace_stats_ok": False,
        "trace_stats_events": 1,
        "trace_stats_start_events": 0,
        "trace_stats_end_events": 0,
        "repaired_query_ok": False,
        "repaired_query_events": 1,
        "repaired_query_start_events": 0,
        "repaired_query_end_events": 0,
        "repaired_query_hop_coverage": 0,
        "main_query_ok": False,
        "main_query_events": 1,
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
        "error": "bad tracekit probe",
    }},
}}))
""",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    report = tmp_path / "bad-trace-boundary.md"
    result = subprocess.run(
        [
            sys.executable,
            str(matrix),
            "--hops",
            "quicktunnel",
            "--report",
            str(report),
            "--json",
        ],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is False
    assert summary["trace_boundary_ok"] is False
    assert summary["trace_boundary_passed_hops"] == 0
    assert summary["trace_contract_ok"] is False
    assert summary["trace_contract_passed_hops"] == 0
    assert summary["tracekit_probe_requested"] is True
    assert summary["tracekit_probe_ok"] is False
    assert summary["tracekit_probe_passed_hops"] == 0
    row = summary["hops"][0]
    assert row["ok"] is False
    assert row["trace_contract_ok"] is False
    assert row["tracekit_probe"] == "real_binary"
    assert row["tracekit_probe_ok"] is False
    assert row["tracekit_contract_gap"] == "probe-failed"
    assert row["error"]
    for issue in (
        "trace 边界未通过",
        "主 trace hop 事件数 99 应为 17",
        "主 trace failed 事件数 0 应为 1",
        "修复重放 trace hop 事件数 0 应为 16",
        "trace 边界未确认主/修复/重派 trace 隔离",
        "trace 事件契约未通过",
        "主 trace 事件契约计数 1 应为 22",
        "修复 trace 事件契约计数 1 应为 17",
        "主 trace hop.start 事件契约计数不一致",
        "修复 trace 不应包含 failed 事件契约计数",
        "trace 事件契约 schema 校验未通过",
        "trace 事件契约逐跳序列校验未通过",
        "trace 事件契约事件集合校验未通过",
        "tracekit CLI 探针未通过",
        "tracekit CLI version 探针未通过",
        "tracekit CLI stats 探针未通过",
        "tracekit CLI stats 必需事件名未覆盖",
        "tracekit CLI 修复 trace stats 未通过",
        "tracekit CLI 修复 trace 查询未通过",
        "tracekit CLI 主 trace hop 查询未通过",
        "tracekit CLI audit.fault 查询未通过",
        "tracekit CLI netlink.redispatch 查询未通过",
        "tracekit CLI platoon.redispatch 查询未通过",
        "tracekit CLI 未确认主/修复/重派 trace 分离",
        "tracekit CLI tail 查询未通过",
        "tracekit CLI contract_gap 应为 none",
    ):
        assert issue in row["error"]

    text = report.read_text(encoding="utf-8")
    for needle in (
        "结论：**失败**（0/1 跳，9/9 项检查）",
        "## 失败明细",
        "trace 边界未通过",
        "trace 事件契约未通过",
        "trace 边界 0/1 通过。",
        "trace 事件契约 0/1 通过。",
        "tracekit CLI 闭环 0/1 通过",
        "tracekit CLI 闭环",
    ):
        assert needle in text
