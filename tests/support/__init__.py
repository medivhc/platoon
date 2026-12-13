"""跨测试目录共用的路径、环境、子进程与 JSON 工具。"""

from __future__ import annotations

from .cli import REPO, SRC, json_stdout, run_cli, src_env, write_spec
from .io import dump_json, load_json, write_text

__all__ = [
    "REPO",
    "SRC",
    "dump_json",
    "json_stdout",
    "load_json",
    "run_cli",
    "src_env",
    "write_spec",
    "write_text",
]
