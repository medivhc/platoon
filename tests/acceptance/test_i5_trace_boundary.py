"""P94 I5 故障 trace 边界与三类 trace 隔离的验收边界。

用例只通过子进程执行 ``scripts/i5_netlink_rehearsal.py`` /
``scripts/i5_fault_matrix.py``，不 import ``platoon`` 内部模块。P94 在 P93 八跳故障
矩阵基础上逐跳核对主 trace 的故障边界（故障前跳双份 start/end、故障跳仅 1 条
status=503 的 ``netlink.hop.failed`` 且无后续跳事件）、``audit.fault`` 与
``netlink.redispatch`` 归属主 trace、修复重放 trace 独立包含 8 跳 start/end 且无
failed，以及 ``platoon.redispatch`` 归属第 3 个独立重派 trace。八个 I5 链路服务
仍全部为明确标注的合同替身，不宣称真实八项目或 15 项目全量联调完成。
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
        assert row["error"] == ""

    text = report.read_text(encoding="utf-8")
    for needle in (
        "# P93 · I5 八跳故障注入矩阵报告",
        "结论：**通过**（8/8 跳，72/72 项检查）",
        "主 trace 事件",
        "修复 trace 事件",
        "主/修复/重派 trace 边界隔离",
        "trace 边界（主/修复/重派 trace 边界隔离）：主 trace 只在初始八跳与故障尝试中",
        "status=503 的 `netlink.hop.failed`",
        "修复重放 trace 独立记录 8 跳各 1 次 start/end、0 条 failed",
        "trace 边界 8/8 通过。",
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
    boundary = summary["trace_boundary"]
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

    text = report.read_text(encoding="utf-8")
    for needle in (
        "故障 trace 边界：ok=yes；main_hops=17；main_failed=1；",
        "repaired_hops=16；repaired_failed=0；repaired_audit_chain=1；"
        "redispatch_trace_events=1；trace_separation=yes",
        "主/修复/重派 trace 边界隔离",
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
    row = summary["hops"][0]
    assert row["ok"] is False
    assert row["error"]
    for issue in (
        "trace 边界未通过",
        "主 trace hop 事件数 99 应为 17",
        "主 trace failed 事件数 0 应为 1",
        "修复重放 trace hop 事件数 0 应为 16",
        "trace 边界未确认主/修复/重派 trace 隔离",
    ):
        assert issue in row["error"]

    text = report.read_text(encoding="utf-8")
    for needle in (
        "结论：**失败**（0/1 跳，9/9 项检查）",
        "## 失败明细",
        "trace 边界未通过",
        "trace 边界 0/1 通过。",
    ):
        assert needle in text
