"""P88 I5 网络全家桶链路排练脚本的验收边界。

用例只通过子进程运行 ``scripts/i5_netlink_rehearsal.py``，不 import
``platoon`` 内部模块。八个 I5 网络服务均为明确标注的合同替身，真实
``platoon serve`` 提供重派入口与 tracekit，可选真实 ``tun-cake netlink check``
校验注册表、Prometheus 指标与共享 trace；报告必须保留未宣称边界。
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
        "# P88 · I5 网络全家桶链路排练报告",
        "结论：**通过**（9/9）",
        "--contract-doubles",
        "Prometheus",
        "tun_cake_check=not_run",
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
