"""跨测试模块共享的路径常量、子进程与文件工具。

测试文件只保留与本用例相关的常量与断言；``python -m platoon`` 调用、
``PYTHONPATH`` 拼接、服务进程与 JSON 读写等低层设施集中在这里。实现分散在
``cli`` / ``http`` / ``io`` 三个子模块，本模块把稳定的公共名字统一导出，
避免调用点依赖内部拆分。
"""

from __future__ import annotations

from .cli import (
    REPO,
    SRC,
    assert_no_traceback,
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

# 旧调用点仍用 ``cli_env`` 这个名字；语义与 ``process_env`` 相同。
cli_env = src_env

__all__ = [
    "REPO",
    "SRC",
    "assert_no_traceback",
    "cli_env",
    "dump_json",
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
