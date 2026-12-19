"""PowerShell 入口脚本的跨平台语法解析。

Windows 整机行为（demo.ps1 / launch.ps1 实际运行）由
``tests/acceptance/test_windows_scripts.py`` 覆盖；这里只解析 6 个入口脚本，
只要本机有 pwsh/powershell 就能运行，让 Linux/macOS 的 CI 与开发机也能提前
发现语法回归。
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "scripts"
POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")

PS_FILES = [
    REPO / "install.ps1",
    SCRIPTS / "_common.ps1",
    SCRIPTS / "launch.ps1",
    SCRIPTS / "demo.ps1",
    SCRIPTS / "clean.ps1",
    SCRIPTS / "check.ps1",
]


@pytest.mark.skipif(
    POWERSHELL is None,
    reason="本机没有 pwsh/powershell；Windows CI 由 tests/acceptance/test_windows_scripts.py 覆盖",
)
def test_powershell_entrypoints_parse() -> None:
    assert POWERSHELL is not None
    for path in PS_FILES:
        assert path.is_file(), f"缺少 Windows 脚本：{path}"
        command = (
            "$errors = $null; "
            "[void][System.Management.Automation.Language.Parser]::"
            f"ParseFile('{path}', [ref]$null, [ref]$errors); "
            "if ($errors.Count -gt 0) { $errors | ForEach-Object { Write-Error $_ }; exit 1 }"
        )
        result = subprocess.run(
            [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=120,
            check=False,
        )
        assert result.returncode == 0, f"{path.name} 语法错误：{result.stderr}"
