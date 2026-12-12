"""P11 发布工程守护：1.0 版本一致性、变更日志与一键端到端验收。"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EXPECTED_VERSION = "1.0.0"


def _run(
    args: list[str],
    *,
    cwd: Path = REPO,
    timeout: int = 180,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    pythonpath = [str(REPO / "src"), str(REPO)]
    if env.get("PYTHONPATH"):
        pythonpath.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath)
    return subprocess.run(
        args,
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def _project_version() -> str:
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])


def test_project_version_is_the_1_0_release() -> None:
    assert _project_version() == EXPECTED_VERSION


def test_version_is_consistent_across_pyproject_package_and_changelog() -> None:
    result = _run([sys.executable, "tools/check_version.py"])

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"version: {EXPECTED_VERSION}" in result.stdout


def test_version_check_rejects_a_mismatched_source(tmp_path: Path) -> None:
    (tmp_path / "src" / "platoon").mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "platoon"\nversion = "1.0.0"\n', encoding="utf-8"
    )
    (tmp_path / "src" / "platoon" / "__init__.py").write_text('__version__ = "0.9.0"\n', encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text("## [1.0.0] - 2026-12-12\n", encoding="utf-8")

    result = _run([sys.executable, "tools/check_version.py", "--root", str(tmp_path)])

    assert result.returncode == 1
    assert "版本不一致" in result.stdout


def test_changelog_has_a_1_0_0_release_entry() -> None:
    text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")

    assert re.search(r"^## \[1\.0\.0\] - \d{4}-\d{2}-\d{2}$", text, re.MULTILINE)


def test_cli_reports_the_1_0_release_version(tmp_path: Path) -> None:
    result = _run([sys.executable, "-m", "platoon", "--version"], cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"platoon {EXPECTED_VERSION}"


def test_release_e2e_script_writes_an_acceptance_report(tmp_path: Path) -> None:
    report = tmp_path / "p11-e2e.md"

    result = _run(
        [
            sys.executable,
            "scripts/e2e_release.py",
            "--report",
            str(report),
            "--skip-runtime",
            "--json",
        ]
    )

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True
    assert summary["passed"] == summary["total"]
    assert summary["total"] >= 8

    text = report.read_text(encoding="utf-8")
    for section in ("录制", "回放", "错误恢复", "P11"):
        assert section in text
