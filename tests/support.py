"""跨测试目录共用的路径、环境与子进程工具。

CLI、契约、验收和发布用例都需要用真实子进程驱动产品。这里集中维护
``PYTHONPATH`` 拼接、``python -m platoon`` 调用和临时文件写入，避免每个
测试文件各复制一份。辅助函数只负责准备运行环境，不包含任何断言语义。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"


def env_with_pythonpath(
    *paths: Path,
    extra: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """复制当前环境，把 ``paths`` 依次前置到 ``PYTHONPATH``。"""
    env = os.environ.copy()
    entries = [str(path) for path in paths]
    existing = env.get("PYTHONPATH")
    if existing:
        entries.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(entries)
    if extra:
        env.update(extra)
    return env


def src_env(*, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """只把 ``src`` 放进 ``PYTHONPATH``，用于 ``python -m platoon``。"""
    return env_with_pythonpath(SRC, extra=extra)


def repo_env(*, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """把 ``src`` 和仓库根目录都放进 ``PYTHONPATH``，用于运行仓库脚本。"""
    return env_with_pythonpath(SRC, REPO, extra=extra)


def run_cli(
    args: Sequence[str],
    *,
    cwd: Path,
    input_text: str | None = None,
    timeout: float = 120,
    env_extra: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """以 ``python -m platoon`` 运行 CLI，返回完整子进程结果。"""
    return subprocess.run(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd,
        env=src_env(extra=env_extra),
        input=input_text,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def run_command(
    args: Sequence[str],
    *,
    cwd: Path = REPO,
    input_text: str | None = None,
    timeout: float = 120,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """运行任意命令；``env=None`` 表示继承当前进程环境。"""
    return subprocess.run(
        list(args),
        cwd=cwd,
        env=None if env is None else dict(env),
        input=input_text,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def run_python(
    script: Path,
    args: Sequence[str] = (),
    *,
    cwd: Path = REPO,
    timeout: float = 120,
) -> subprocess.CompletedProcess[str]:
    """用当前解释器运行仓库内脚本，并把 ``src``/仓库根加入 ``PYTHONPATH``。"""
    return run_command(
        [sys.executable, str(script), *args],
        cwd=cwd,
        timeout=timeout,
        env=repo_env(),
    )


def write_text(path: Path, text: str, *, parents: bool = False) -> Path:
    """写入 UTF-8 文本并返回路径，供测试内联构造 Spec/录制。"""
    if parents:
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def json_output(result: subprocess.CompletedProcess[str]) -> Any:
    """断言命令成功并解析 stdout 中的 JSON。"""
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def assert_no_traceback(result: subprocess.CompletedProcess[str]) -> None:
    """错误路径也不能把 traceback 漏给用户。"""
    assert "Traceback" not in result.stderr, result.stderr


def project_version() -> str:
    """读取 ``pyproject.toml`` 中声明的项目版本。"""
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])
