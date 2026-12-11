"""工作区夹具自身的检查：不依赖 platoon.api，也不依赖全局 git 配置。"""

from __future__ import annotations

import subprocess

from tests.e2e.harness.workspace import create_workspace_repo


def test_workspace_fixture_creates_a_main_branch_repo(tmp_path):
    repo = create_workspace_repo(tmp_path)

    branch = subprocess.run(
        ["git", "symbolic-ref", "--short", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert branch == "main"
    assert (repo / "ok.txt").read_text().strip() == "no"
    assert subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True).returncode == 0
