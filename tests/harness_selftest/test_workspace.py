"""工作区夹具自身的检查：不依赖 platoon.api，也不依赖全局 git 配置。"""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path
from typing import Any

from platoon import workspace
from platoon.workspace import WorkspaceManager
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


def test_workspace_manager_retries_a_transient_worktree_add_failure(tmp_path, monkeypatch):
    """并行创建时 git 偶尔读到另一个 worktree 的半成品元数据；重试后应成功。"""
    repo = create_workspace_repo(tmp_path)
    manager = WorkspaceManager(repo=repo, root=tmp_path / "trees")
    real_git = workspace._git
    calls = {"add": 0}
    guard = threading.Lock()

    def flaky_git(cwd: Path, *args: str, check: bool = True) -> str:
        if args[:2] == ("worktree", "add"):
            with guard:
                calls["add"] += 1
                first = calls["add"] == 1
            if first:
                raise RuntimeError("git worktree add 失败：无法读取 .git/worktrees/pm/commondir：成功")
        return real_git(cwd, *args, check=check)

    monkeypatch.setattr(workspace, "_git", flaky_git)

    created: dict[str, Any] = manager.create_all("demo", ["pm", "dev"])

    assert list(created) == ["pm", "dev"]
    assert calls["add"] >= 3, "第一次 add 失败后应重试"
    for name in ("pm", "dev"):
        assert created[name].root.is_dir()
        assert (created[name].root / ".git").is_file()
