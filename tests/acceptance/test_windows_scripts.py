"""Windows/PowerShell 单命令脚本：语法检查与 demo 闭环。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "scripts"
POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")

pytestmark = pytest.mark.skipif(
    os.name != "nt" or POWERSHELL is None,
    reason="只在 Windows + PowerShell 环境运行；Linux 由 test_user_journey.py 覆盖",
)

PS_FILES = [
    REPO / "install.ps1",
    SCRIPTS / "_common.ps1",
    SCRIPTS / "launch.ps1",
    SCRIPTS / "demo.ps1",
    SCRIPTS / "clean.ps1",
    SCRIPTS / "check.ps1",
]


def _run(
    args: list[str], *, cwd: Path = REPO, input_text: str | None = None
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PLATOON_PYTHON"] = sys.executable
    pythonpath = [str(REPO / "src"), str(REPO)]
    if env.get("PYTHONPATH"):
        pythonpath.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath)
    return subprocess.run(
        args,
        cwd=cwd,
        env=env,
        input=input_text,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=120,
        check=False,
    )


def test_powershell_scripts_parse() -> None:
    for path in PS_FILES:
        assert path.is_file(), f"缺少 Windows 脚本：{path}"
        command = (
            "$errors = $null; "
            "[void][System.Management.Automation.Language.Parser]::"
            f"ParseFile('{path}', [ref]$null, [ref]$errors); "
            "if ($errors.Count -gt 0) { $errors | ForEach-Object { Write-Error $_ }; exit 1 }"
        )
        result = _run([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command])
        assert result.returncode == 0, f"{path.name} 语法错误：{result.stderr}"


def test_demo_ps1_runs_and_replays(tmp_path: Path) -> None:
    out = tmp_path / "demo"

    result = _run(
        [
            POWERSHELL,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(SCRIPTS / "demo.ps1"),
            "-Out",
            str(out),
        ]
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "verified: true" in result.stdout
    recording = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert recording["tasks"]["t1"]["state"] == "succeeded"
    assert recording["tasks"]["t1"]["children"] == ["t2", "t3"]


def test_launch_ps1_reads_commands_from_stdin(tmp_path: Path) -> None:
    org = tmp_path / "org.yaml"
    org.write_text(
        "org: ps-demo\nroles:\n  pm:\n    reports_to: null\n    budget: 100\n    model: scripted\n",
        encoding="utf-8",
    )

    result = _run(
        [
            POWERSHELL,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(SCRIPTS / "launch.ps1"),
            str(org),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--json",
        ],
        input_text="agents\nquit\n",
    )

    assert result.returncode == 0, result.stderr
    assert "pm" in result.stdout
