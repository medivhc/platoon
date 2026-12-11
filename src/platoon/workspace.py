"""每个 agent 的 git worktree：创建、路径约束、变更 diff、清理。"""

from __future__ import annotations

import shlex
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import ERR_FILE_NOT_FOUND, ERR_OUTSIDE_WORKSPACE, PlatoonError

_TEST_TIMEOUT_S = 120


@dataclass
class Workspace:
    """一个 agent 独立的工作副本。"""

    root: Path
    base_sha: str
    test_command: str

    def resolve_path(self, path: str) -> Path:
        """把相对路径解析到工作区内；越界抛 ``PlatoonError(outside_workspace)``。"""
        root = self.root.resolve()
        target = (self.root / path).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            raise PlatoonError(ERR_OUTSIDE_WORKSPACE, reason=f"路径越出工作区：{path}") from None
        return target

    def read_file(self, path: str) -> str:
        target = self.resolve_path(path)
        try:
            return target.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise PlatoonError(ERR_FILE_NOT_FOUND, reason=f"文件不存在：{path}") from None

    def write_file(self, path: str, content: str) -> None:
        target = self.resolve_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    def run_tests(self) -> dict[str, Any]:
        argv = shlex.split(self.test_command)
        if not argv:
            return {"passed": False, "output": "测试命令为空"}
        try:
            completed = subprocess.run(
                argv,
                cwd=self.root,
                capture_output=True,
                text=True,
                timeout=_TEST_TIMEOUT_S,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            output = _merge_output(exc.stdout, exc.stderr)
            return {"passed": False, "output": output}
        output = _merge_output(completed.stdout, completed.stderr)
        return {"passed": completed.returncode == 0, "output": output}

    def diff(self) -> str:
        _git(self.root, "add", "-A")
        return _git(self.root, "diff", "--cached", "--binary", "--no-ext-diff", self.base_sha)

    def cleanup(self) -> None:
        manager = getattr(self, "_manager", None)
        if manager is not None:
            manager.remove(self)


@dataclass
class WorkspaceManager:
    """为一个组织创建和回收全部 agent 的 worktree。"""

    repo: Path
    root: Path
    _created: list[Path] = field(default_factory=list)
    _base_sha: str = ""

    def __post_init__(self) -> None:
        self.repo = Path(self.repo).resolve()
        self.root = Path(self.root)
        self._base_sha = _git(self.repo, "rev-parse", "HEAD").strip()

    def create(self, org: str, agent: str) -> Workspace:
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / f"{_safe(org)}-{_safe(agent)}"
        if path.exists():
            _git(self.repo, "worktree", "remove", "--force", str(path), check=False)
            shutil.rmtree(path, ignore_errors=True)
        _git(self.repo, "worktree", "add", "--detach", str(path), self._base_sha)
        self._created.append(path)
        workspace = Workspace(root=path, base_sha=self._base_sha, test_command="")
        workspace._manager = self  # type: ignore[attr-defined]
        return workspace

    def remove(self, workspace: Workspace) -> None:
        path = Path(workspace.root)
        _git(self.repo, "worktree", "remove", "--force", str(path), check=False)
        shutil.rmtree(path, ignore_errors=True)
        if path in self._created:
            self._created.remove(path)
        _git(self.repo, "worktree", "prune", check=False)

    def cleanup(self) -> None:
        for path in list(reversed(self._created)):
            _git(self.repo, "worktree", "remove", "--force", str(path), check=False)
            shutil.rmtree(path, ignore_errors=True)
        self._created.clear()
        _git(self.repo, "worktree", "prune", check=False)


def _safe(value: str) -> str:
    return "".join(char if char.isalnum() or char in {"-", "_"} else "-" for char in value) or "agent"


def _merge_output(stdout: str | bytes | None, stderr: str | bytes | None) -> str:
    parts: list[str] = []
    for item in (stdout, stderr):
        if item is None:
            continue
        if isinstance(item, bytes):
            item = item.decode("utf-8", errors="replace")
        parts.append(item)
    return "".join(parts)


def _git(cwd: Path, *args: str, check: bool = True) -> str:
    completed = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if check and completed.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 失败：{completed.stderr.strip()}")
    return completed.stdout
