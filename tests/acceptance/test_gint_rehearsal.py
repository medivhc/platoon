"""P86 G-INT 故障注入闭环排练脚本的验收边界。

用例只运行 ``scripts/gint_rehearsal.py``，不 import ``platoon`` 内部模块。
默认用明确标注的合同替身验证闭环与报告；真实 Go 二进制排练由维护者在
本地或发布环境中用 ``--require-real`` 额外取证。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "gint_rehearsal.py"


def test_gint_rehearsal_contract_doubles_cover_full_loop(tmp_path: Path) -> None:
    report = tmp_path / "p86-gint-rehearsal.md"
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
    assert summary["components"] == {
        "platoon": {
            "mode": "python_subprocess",
            "detail": "python -m platoon serve (real HTTP + trace)",
        },
        "floweye": {
            "mode": "contract_double",
            "detail": "in-process 503/200 contract double",
        },
        "watchtower-go": {
            "mode": "contract_double",
            "detail": "in-process probe/threshold/redispatch contract double",
        },
        "nexus-ui": {
            "mode": "contract_double",
            "detail": "in-process aggregator/redispatch contract double",
        },
    }

    text = report.read_text(encoding="utf-8")
    for needle in (
        "# P86 · G-INT 故障注入闭环排练报告",
        "结论：**通过**（9/9）",
        "--contract-doubles",
        "探测发现",
        "platoon 重派",
        "trace 定位",
        "nexus-ui 故障可见",
        "重派修复",
        "修复与防重派",
        "nexus-ui 修复可见",
        "`contract_double`",
        "platoon.redispatch",
        "本轮不宣称 15 个项目全部真实联调完成",
    ):
        assert needle in text


def test_gint_rehearsal_require_real_rejects_missing_binaries(tmp_path: Path) -> None:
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
    assert "--require-real 需要真实可执行文件" in result.stderr
    assert "缺少：floweye, watchtower-go, nexus-ui" in result.stderr
    assert not report.exists()


def test_gint_rehearsal_rejects_missing_explicit_binary(tmp_path: Path) -> None:
    report = tmp_path / "should-not-exist.md"
    missing = tmp_path / "missing-watchtower"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--watchtower",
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
    assert "watchtower-go 可执行文件不存在" in result.stderr
    assert not report.exists()
