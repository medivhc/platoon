"""跨测试模块共享的路径、环境、子进程、HTTP 与文件工具。

``tests.support.cli`` 提供 CLI/进程工具，``tests.support.io`` 提供 JSON 文件
工具，``tests.support.http`` 提供 HTTP 探测。本模块把常用名字统一重新导出，
让调用方既可按子模块导入，也可直接从 ``tests.support`` 导入。
"""

from __future__ import annotations

from .cli import (
    REPO,
    SRC,
    assert_no_traceback,
    cli_env,
    env_with_pythonpath,
    free_port,
    json_result,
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
from .io import dump_json, load_json, write_text

__all__ = [
    "REPO",
    "SRC",
    "assert_no_traceback",
    "cli_env",
    "dump_json",
    "env_with_pythonpath",
    "free_port",
    "json_result",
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
