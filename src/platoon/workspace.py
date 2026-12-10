"""每个 agent 的 git worktree：创建、路径约束、变更 diff、清理。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class Workspace:
    """一个 agent 独立的工作副本。"""

    root: Path
    base_sha: str
    test_command: str

    def resolve_path(self, path: str) -> Path:
        """把相对路径解析到工作区内；越界抛 ``PlatoonError(outside_workspace)``。"""
        raise NotImplementedError("Workspace.resolve_path 尚未实现")

    def read_file(self, path: str) -> str:
        raise NotImplementedError("Workspace.read_file 尚未实现")

    def write_file(self, path: str, content: str) -> None:
        raise NotImplementedError("Workspace.write_file 尚未实现")

    def run_tests(self) -> dict[str, Any]:
        raise NotImplementedError("Workspace.run_tests 尚未实现")

    def diff(self) -> str:
        raise NotImplementedError("Workspace.diff 尚未实现")

    def cleanup(self) -> None:
        raise NotImplementedError("Workspace.cleanup 尚未实现")


class WorkspaceManager:
    """为一个组织创建和回收全部 agent 的 worktree。"""

    def __init__(self, *, repo: Path, root: Path) -> None:
        raise NotImplementedError("WorkspaceManager 尚未实现")

    def create(self, org: str, agent: str) -> Workspace:
        raise NotImplementedError("WorkspaceManager.create 尚未实现")

    def cleanup(self) -> None:
        raise NotImplementedError("WorkspaceManager.cleanup 尚未实现")
