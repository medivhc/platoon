"""临时 git 工作区的构建逻辑（F-AGENT-004）。

用例需要的是一个真实的 git 仓库，而不是 mock。把创建逻辑集中在这里，
既让夹具保持简单，也便于基础设施自检直接验证它。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# 工作区仓库的测试命令：ok.txt 的内容是 yes 时通过。
# Windows 的解释器可能位于带空格的路径（如 ``C:\Program Files\...``），需要整体加引号；
# ``platoon.platforms.split_command_line`` 会按平台规则把外层引号剥掉。
_PYTHON_EXE = f'"{sys.executable}"' if " " in sys.executable else sys.executable
WORKSPACE_TEST = f"{_PYTHON_EXE} check.py"
CHECK_PY = "import sys\nsys.exit(0 if open('ok.txt').read().strip() == 'yes' else 1)\n"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def create_workspace_repo(root: Path) -> Path:
    """在 root 下建一个初始测试不通过的真实 git 仓库。"""
    repo = root / "repo"
    repo.mkdir()
    (repo / "check.py").write_text(CHECK_PY)
    (repo / "ok.txt").write_text("no\n")
    (repo / "README.md").write_text("demo\n")

    # 不依赖 `git init -b main`：该选项在 git 2.28 才加入，老环境里会直接失败。
    # 先普通 init，再把未出生的 HEAD 指向 main，等价且兼容 git 2.x 全系。
    _git(repo, "init", "-q")
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init")
    return repo
