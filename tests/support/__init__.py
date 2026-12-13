"""跨测试模块共享的路径常量、子进程与 JSON 工具。

包内按用途拆到 ``cli`` / ``io`` / ``http``，这里统一 re-export，保证旧调用点
（``from tests.support import ...``）在重构后仍然可用。
"""

from __future__ import annotations

import subprocess

from .cli import (
    REPO,
    SRC,
    cli_env,
    env_with_pythonpath,
    json_stdout,
    process_env,
    project_version,
    readline,
    repo_env,
    run_cli,
    run_command,
    run_python,
    src_env,
    stderr_when_stopped,
    write_spec,
)
from .http import free_port
from .io import dump_json, load_json, write_text

__all__ = [
    "REPO",
    "SRC",
    "cli_env",
    "dump_json",
    "env_with_pythonpath",
    "free_port",
    "json_stdout",
    "load_json",
    "process_env",
    "project_version",
    "readline",
    "repo_env",
    "run_cli",
    "run_command",
    "run_python",
    "src_env",
    "stderr_when_stopped",
    "write_spec",
    "write_text",
]


def assert_no_traceback(result: subprocess.CompletedProcess[str]) -> None:
    """断言子进程 stderr 不含 traceback，错误只走稳定的 ``<code>: <reason>``。"""
    assert "Traceback" not in result.stderr, result.stderr
