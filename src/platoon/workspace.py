"""每个 agent 的 git worktree：创建、路径约束、变更 diff、清理。"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import ERR_FILE_NOT_FOUND, ERR_OUTSIDE_WORKSPACE, PlatoonError
from .platforms import child_env, safe_rmtree, shell_argv

_TEST_TIMEOUT_S = 120
# worktree 创建是外部 git 子进程，按角色并行能把启动时间从“角色数 × 单次 git”压到
# 接近“一次 git”的量级。上限避免大组织一次拉起过多进程。
_MAX_WORKTREE_WORKERS = 8
# git 并行 `worktree add` 时偶尔会读到另一个 worktree 尚未写完的元数据
# （典型报错：无法读取 .git/worktrees/<name>/commondir），这是 git 侧的瞬时竞态。
# 重试前先移除半成品并 prune，避免把一次偶发失败暴露成组织启动失败。
_WORKTREE_ADD_RETRIES = 3
_WORKTREE_RETRY_DELAY_S = 0.05


@dataclass
class Workspace:
    """一个 agent 独立的工作副本。"""

    root: Path
    base_sha: str
    test_command: str
    test_shell: str = "auto"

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
        try:
            argv = shell_argv(self.test_command, shell=self.test_shell)
        except ValueError as exc:
            return {"passed": False, "output": str(exc)}
        if not argv:
            return {"passed": False, "output": "测试命令为空"}
        try:
            completed = subprocess.run(
                argv,
                cwd=self.root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=child_env(),
                timeout=_TEST_TIMEOUT_S,
                check=False,
            )
        except (OSError, ValueError) as exc:
            # 命令不存在、PowerShell 策略拒绝等都属于“测试没通过”，不应打断组织。
            return {"passed": False, "output": str(exc)}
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
        workspace = self._add(self.root / f"{_safe(org)}-{_safe(agent)}")
        self._created.append(workspace.root)
        return workspace

    def create_all(self, org: str, agents: Sequence[str]) -> dict[str, Workspace]:
        """并行创建全部 agent 的 worktree，并按传入顺序返回。

        启动阶段还没有调度线程，worktree 之间互不依赖；并发只影响创建耗时，不影响
        角色顺序、任务 ID 或事件顺序。任一创建失败时清理本次尝试过的全部路径，
        与 DESIGN 第 14.1 节“启动失败不留下 worktree”一致。
        """
        self.root.mkdir(parents=True, exist_ok=True)
        paths = {agent: self.root / f"{_safe(org)}-{_safe(agent)}" for agent in agents}
        if not paths:
            return {}

        workers = min(len(paths), _MAX_WORKTREE_WORKERS)
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="platoon-worktree") as pool:
            futures = {agent: pool.submit(self._add, path) for agent, path in paths.items()}
            try:
                created = {agent: futures[agent].result() for agent in paths}
            except BaseException:
                self._remove_paths(paths.values())
                raise

        self._created.extend(created[agent].root for agent in paths)
        return created

    def _add(self, path: Path) -> Workspace:
        if path.exists():
            _git(self.repo, "worktree", "remove", "--force", str(path), check=False)
            safe_rmtree(path)
        self._add_worktree(path)
        workspace = Workspace(root=path, base_sha=self._base_sha, test_command="")
        workspace._manager = self  # type: ignore[attr-defined]
        return workspace

    def _add_worktree(self, path: Path) -> None:
        """创建单个 worktree；对 git 并行写元数据时的瞬时竞态做有限重试。"""
        last: RuntimeError | None = None
        for attempt in range(_WORKTREE_ADD_RETRIES):
            try:
                _git(self.repo, "worktree", "add", "--detach", str(path), self._base_sha)
                return
            except RuntimeError as exc:
                last = exc
                _git(self.repo, "worktree", "remove", "--force", str(path), check=False)
                safe_rmtree(path)
                _git(self.repo, "worktree", "prune", check=False)
                if attempt + 1 < _WORKTREE_ADD_RETRIES:
                    time.sleep(_WORKTREE_RETRY_DELAY_S * (attempt + 1))
        if last is not None:
            raise last

    def _remove_paths(self, paths: Iterable[Path]) -> None:
        for path in paths:
            _git(self.repo, "worktree", "remove", "--force", str(path), check=False)
            safe_rmtree(path)
        _git(self.repo, "worktree", "prune", check=False)

    def remove(self, workspace: Workspace) -> None:
        path = Path(workspace.root)
        _git(self.repo, "worktree", "remove", "--force", str(path), check=False)
        safe_rmtree(path)
        if path in self._created:
            self._created.remove(path)
        _git(self.repo, "worktree", "prune", check=False)

    def cleanup(self) -> None:
        for path in list(reversed(self._created)):
            _git(self.repo, "worktree", "remove", "--force", str(path), check=False)
            safe_rmtree(path)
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
        encoding="utf-8",
        errors="replace",
        env=child_env(),
        check=False,
    )
    if check and completed.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 失败：{completed.stderr.strip()}")
    return completed.stdout
