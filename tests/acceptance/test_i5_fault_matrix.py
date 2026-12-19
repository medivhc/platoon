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
    ):
        assert needle in text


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
