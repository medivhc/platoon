"""内置工具：read_file / write_file / run_tests。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .workspace import Workspace


def read_file(workspace: Workspace, args: Mapping[str, Any]) -> dict[str, Any]:
    return {"content": workspace.read_file(str(args["path"]))}


def write_file(workspace: Workspace, args: Mapping[str, Any]) -> dict[str, Any]:
    workspace.write_file(str(args["path"]), str(args.get("content", "")))
    return {}


def run_tests(workspace: Workspace, args: Mapping[str, Any]) -> dict[str, Any]:
    return workspace.run_tests()


def call_tool(name: str, workspace: Workspace, args: Mapping[str, Any]) -> dict[str, Any]:
    """按工具名分派；未知工具由调用方先按 ``tool_not_allowed`` 拦截。"""
    if name == "read_file":
        return read_file(workspace, args)
    if name == "write_file":
        return write_file(workspace, args)
    if name == "run_tests":
        return run_tests(workspace, args)
    raise ValueError(f"未知工具 {name}")
