"""内置工具：read_file / write_file / run_tests。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .workspace import Workspace


def read_file(workspace: Workspace, args: Mapping[str, Any]) -> dict[str, Any]:
    raise NotImplementedError("read_file 尚未实现")


def write_file(workspace: Workspace, args: Mapping[str, Any]) -> dict[str, Any]:
    raise NotImplementedError("write_file 尚未实现")


def run_tests(workspace: Workspace, args: Mapping[str, Any]) -> dict[str, Any]:
    raise NotImplementedError("run_tests 尚未实现")


def call_tool(name: str, workspace: Workspace, args: Mapping[str, Any]) -> dict[str, Any]:
    """按工具名分派；未知工具由调用方先按 ``tool_not_allowed`` 拦截。"""
    raise NotImplementedError("call_tool 尚未实现")
