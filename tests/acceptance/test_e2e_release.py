"""P58 发布回放稳定性验收：``scripts/e2e_release.py`` 的边界检查。

用例只执行发布验收脚本，由脚本像真实用户一样运行源码树 CLI；不 import ``platoon``
内部模块。这里守住回放稳定性的四条边界：重复回放一致、缺失录制、结构缺失/空录制与
未知任务过滤都必须返回稳定错误码，而不是 traceback。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "e2e_release.py"


def test_e2e_release_covers_replay_boundaries(tmp_path: Path) -> None:
    report = tmp_path / "p11-release-e2e.md"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--skip-runtime",
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=180,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary == {
        "ok": True,
        "total": 14,
        "passed": 14,
        "failed": 0,
        "report": str(report),
    }

    text = report.read_text(encoding="utf-8")
    for needle in (
        "确定性回放并校验一致性",
        "重复回放结果稳定",
        "缺失录制文件返回稳定错误",
        "结构缺失录制返回稳定错误",
        "空录制返回稳定错误",
        "未知任务过滤返回稳定错误",
        "结论：**通过**（14/14）",
    ):
        assert needle in text
