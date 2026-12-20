"""P97 I5 多故障级联注入排练脚本的验收边界。

用例只通过子进程运行 ``scripts/i5_multifault_rehearsal.py``，不 import ``platoon``
内部模块。排练在同一个真实 ``python -m platoon serve`` 子进程与同一组八个明确标注的
合同替身上同时注入多个 503 故障，按八跳链路顺序逐跳定位、调用真实
``POST /api/redispatch`` 重派、收口 ``i5-netlink-repair``、修复后推进到下一个故障跳，
最后全链修复重放成功。断言只依赖子进程真实输出（JSON 摘要与报告文本），不预置任何
通过结果；八个 I5 网络服务仍全部为 ``contract_double``，不宣称真实八项目或 15 项目
全量联调完成。
"""

from __future__ import annotations

import itertools
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "i5_multifault_rehearsal.py"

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


def _run(tmp_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--contract-doubles", *args],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=180,
        check=False,
    )


def test_i5_multifault_rehearsal_injects_and_recovers_cascade(tmp_path: Path) -> None:
    report = tmp_path / "p97-i5-multifault.md"
    result = _run(
        tmp_path,
        "--fault-hops",
        "certmesh,quicktunnel",
        "--report",
        str(report),
        "--json",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True
    assert summary["total"] == summary["passed"]
    assert summary["failed"] == 0
    assert summary["report"] == str(report)
    assert summary["chain_id"] == "i5-netlink"

    # 输入顺序与链路顺序不同时仍按八跳链路顺序逐跳处理。
    assert summary["fault_hops"] == ["quicktunnel", "certmesh"]
    assert summary["fault_count"] == 2
    assert summary["work_packages"] == ["i5:quicktunnel", "i5:certmesh"]
    assert len(summary["task_ids"]) == 2
    assert all(summary["task_ids"])
    assert len(set(summary["task_ids"])) == 2

    # 真实 serve 子进程证据：进程号、listening 日志与 /healthz 都来自子进程。
    serve = summary["serve"]
    assert serve["pid"] > 0
    assert serve["health_status"] == 200
    assert serve["listening"] is True
    assert serve["identity"] == "platoon"
    assert serve["base_url"].startswith("http://127.0.0.1:")
    assert serve["log"] == "platoon.log"

    components = summary["components"]
    assert components["platoon"] == {
        "mode": "python_subprocess",
        "detail": "python -m platoon serve (real HTTP + trace)",
    }
    assert set(components) == {"platoon", *HOPS}
    for hop in HOPS:
        assert components[hop]["mode"] == "contract_double"
        assert components[hop]["detail"]

    # 逐跳级联证据：越靠后的故障跳应完成更多链路跳，且每次只有一个 503。
    attempts = summary["attempts"]
    assert [item["hop"] for item in attempts] == ["quicktunnel", "certmesh"]
    assert [item["hop_index"] for item in attempts] == [1, 6]
    assert attempts[0]["completed_count"] == 0
    assert attempts[1]["completed_count"] == 5
    assert attempts[1]["completed"] == list(HOPS[:5])
    for index, attempt in enumerate(attempts, 1):
        assert attempt["index"] == index
        assert attempt["failed_hop"] == attempt["hop"]
        assert attempt["health_status"] == 503
        assert attempt["audit_fault_events"] == 1
        assert attempt["netlink_redispatch_events"] == 1
        assert attempt["redispatch_trace_events"] == 1
        assert attempt["task_state"] == "succeeded"
        assert attempt["artifact"] == "i5-netlink-repair"
        assert attempt["trace_id"].startswith("0x")
        assert attempt["redispatch_trace_id"].startswith("0x")
        evidence = attempt["trace_evidence"]
        assert evidence["ok"] is True, evidence["errors"]
        assert evidence["fault_hop"] == attempt["hop"]
        assert evidence["hop_events"] == 2 * attempt["hop_index"] - 1
        assert evidence["errors"] == []

    # 两次故障尝试与修复重放使用互不相同的 trace id。
    chain_traces = [
        summary["baseline_trace_id"],
        *summary["attempt_trace_ids"],
        summary["repaired_trace_id"],
    ]
    assert len(set(chain_traces)) == len(chain_traces)
    assert summary["chain_trace_separation_ok"] is True
    assert summary["redispatch_trace_isolated"] is True
    for trace in summary["redispatch_trace_ids"]:
        assert trace
        assert trace not in chain_traces

    assert summary["metrics_tasks"] == {"total": 2, "non_terminal": 0, "succeeded": 2}
    replay = summary["replay_evidence"]
    assert replay["ok"] is True
    assert replay["trace_id"] == summary["repaired_trace_id"]
    assert replay["hop_events"] == len(HOPS) * 2
    assert replay["errors"] == []

    text = report.read_text(encoding="utf-8")
    for needle in (
        "# P97 · I5 多故障级联注入排练报告",
        "结论：**通过**",
        "--fault-hops",
        "同时注入故障跳：`quicktunnel, certmesh`",
        "identity=platoon",
        "## 级联明细",
        "## 检查明细",
        "真实 platoon 与八个 I5 合同替身启动并完成健康基线",
        "注入故障前八跳链路完整通过",
        "多个故障跳同时返回 503",
        "故障定位 #1",
        "故障定位 #2",
        "重派 #1",
        "重派 #2",
        "重派收口 #1",
        "重派收口 #2",
        "级联推进",
        "逐跳重派收口",
        "全链修复重放",
        "全链收口",
        "i5-netlink-repair",
        "`contract_double`",
        "netlink.hop.failed",
        "audit.fault",
        "platoon.redispatch",
        "netlink.redispatch",
        "不是真实集群故障注入",
        "不宣称 15 个项目全量真实联调完成",
    ):
        assert needle in text, needle


def test_i5_multifault_rehearsal_three_hops_advance_monotonically(tmp_path: Path) -> None:
    report = tmp_path / "p97-i5-multifault-three.md"
    result = _run(
        tmp_path,
        "--fault-hops",
        "gopaste,tun-cake,fwdstack",
        "--report",
        str(report),
        "--json",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True
    assert summary["fault_hops"] == ["tun-cake", "fwdstack", "gopaste"]
    assert summary["fault_count"] == 3

    attempts = summary["attempts"]
    completed = [item["completed_count"] for item in attempts]
    assert completed == sorted(completed)
    assert len(set(completed)) == 3
    assert completed == [2, 3, 7]
    # 修复前一跳后，链路必须真正越过它继续前进。
    for previous, current in itertools.pairwise(attempts):
        assert previous["hop"] in current["completed"]
        assert current["completed_count"] > previous["completed_count"]
    assert summary["metrics_tasks"] == {"total": 3, "non_terminal": 0, "succeeded": 3}
    assert len(set(summary["task_ids"])) == 3
    assert len(summary["attempt_trace_ids"]) == 3
    assert len(set(summary["attempt_trace_ids"])) == 3
    assert all(item["trace_evidence"]["ok"] for item in attempts)


def test_i5_multifault_rehearsal_rejects_invalid_fault_hops(tmp_path: Path) -> None:
    single = tmp_path / "single.md"
    result = _run(tmp_path, "--fault-hops", "certmesh", "--report", str(single), "--json")
    assert result.returncode == 1
    assert "至少需要两个故障跳" in result.stderr
    assert not single.exists()
    assert result.stdout == ""

    unknown = tmp_path / "unknown.md"
    result = _run(tmp_path, "--fault-hops", "nope,certmesh", "--report", str(unknown), "--json")
    assert result.returncode == 1
    assert "未知故障跳 nope" in result.stderr
    assert not unknown.exists()

    duplicate = tmp_path / "duplicate.md"
    result = _run(tmp_path, "--fault-hops", "logboat,logboat", "--report", str(duplicate), "--json")
    assert result.returncode == 1
    assert "故障跳重复" in result.stderr
    assert not duplicate.exists()
