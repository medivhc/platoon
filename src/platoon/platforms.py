"""跨平台兼容层：命令解析、shell 选择、虚拟环境路径与清理。

Platoon 的核心逻辑是纯 Python，Windows、Linux、macOS 与 Android/Termux 共用同一套
代码。真正需要区分的只有边界：

- Windows 使用 ``cmd.exe`` / PowerShell 的引号规则，反斜杠是路径分隔符而不是转义符；
- 虚拟环境的可执行文件在 ``Scripts\\*.exe``，POSIX 在 ``bin/*``；
- Windows 删除被 git 标记为只读的文件前需要先恢复写权限；
- Android/Termux 是 POSIX 用户态，但没有 systemd，也不应假设 ``/tmp`` 或 ``/bin/sh`` 存在。

本模块只做这些“平台事实”的封装，不引入第三方依赖，也不改变组织行为。
"""

from __future__ import annotations

import contextlib
import os
import shlex
import shutil
import stat
import sys
from collections.abc import Mapping
from pathlib import Path

WINDOWS = os.name == "nt"
POSIX = os.name == "posix"

SHELLS = frozenset({"auto", "direct", "sh", "bash", "powershell", "pwsh", "cmd"})


def is_android() -> bool:
    """是否运行在 Android/Termux 用户态。

    CPython 官方 Android 构建会提供 ``sys.platform == "android"``；Termux 里则是普通
    Linux 解释器，需要结合 Android 根目录与 Termux 的 ``PREFIX`` 判断。
    """
    if sys.platform == "android":
        return True
    prefix = os.environ.get("PREFIX", "")
    return bool(os.environ.get("ANDROID_ROOT")) and prefix.startswith("/data/data/com.termux/")


def platform_name() -> str:
    """返回适合出现在日志、报告与 CI 中的简短平台名。"""
    if WINDOWS:
        return "windows"
    if is_android():
        return "android"
    if sys.platform == "darwin":
        return "macos"
    return sys.platform


def split_command_line(line: str, *, windows: bool | None = None) -> list[str]:
    """按目标平台的规则把一行命令拆成 argv。

    POSIX 沿用 :func:`shlex.split`。Windows 不能使用 POSIX 规则：``C:\\work`` 中的
    反斜杠会被吃掉。这里用非 POSIX 模式保留反斜杠，再只剥掉成对的外层引号，
    足以覆盖 CLI 手工输入和组织声明里的测试命令。
    """
    if windows is None:
        windows = WINDOWS
    if not windows:
        return shlex.split(line)
    try:
        tokens = shlex.split(line, comments=False, posix=False)
    except ValueError:
        raise
    return [_strip_quotes(token) for token in tokens]


def _strip_quotes(token: str) -> str:
    if len(token) >= 2 and token[0] == token[-1] and token[0] in {"'", '"'}:
        return token[1:-1]
    return token


def shell_argv(command: str, *, shell: str = "auto") -> list[str]:
    """把组织声明中的测试命令转换成可执行的 argv。

    ``auto``（默认）按当前平台直接拆参数，不经过 shell；需要``&&``、管道或
    PowerShell 语法时显式声明 ``sh`` / ``bash`` / ``powershell`` / ``pwsh`` / ``cmd``。
    """
    normalized = (shell or "auto").strip().lower()
    if normalized not in SHELLS:
        allowed = ", ".join(sorted(SHELLS))
        raise ValueError(f"不支持的 workspace.shell：{shell!r}（可选：{allowed}）")

    if normalized in {"auto", "direct"}:
        return split_command_line(command)
    if normalized in {"sh", "bash"}:
        executable = shutil.which(normalized)
        if executable is None:
            raise ValueError(f"找不到 shell：{normalized}")
        return [executable, "-c", command]
    if normalized in {"powershell", "pwsh"}:
        executable = shutil.which("pwsh") or shutil.which("powershell") or shutil.which("powershell.exe")
        if executable is None:
            raise ValueError("找不到 PowerShell（尝试安装 pwsh，或使用 shell: cmd）")
        return [
            executable,
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            command,
        ]
    # cmd.exe：只用 Windows 自带命令解释器；非 Windows 上显式声明 cmd 也能得到
    # 清晰的错误，而不是一个难懂的 FileNotFoundError。
    executable = os.environ.get("COMSPEC") or shutil.which("cmd.exe") or "cmd.exe"
    return [executable, "/d", "/s", "/c", command]


def child_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """子进程环境：统一 UTF-8，避免 Windows 代码页让中文输出变成乱码。

    只做 ``setdefault``，不覆盖用户显式设置的值。
    """
    env = dict(os.environ if base is None else base)
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def venv_bin_dir(venv: Path | str, *, windows: bool | None = None) -> Path:
    """返回虚拟环境中放可执行文件的目录（``Scripts`` 或 ``bin``）。"""
    if windows is None:
        windows = WINDOWS
    return Path(venv) / ("Scripts" if windows else "bin")


def venv_executable(name: str, venv: Path | str, *, windows: bool | None = None) -> Path:
    """返回虚拟环境内某个可执行文件的路径，自动补 Windows 的 ``.exe``。"""
    if windows is None:
        windows = WINDOWS
    suffix = ".exe" if windows and not name.lower().endswith(".exe") else ""
    return venv_bin_dir(venv, windows=windows) / f"{name}{suffix}"


def safe_rmtree(path: Path | str) -> None:
    """删除目录；Windows 上先恢复只读文件权限，避免 git worktree 清理失败。"""
    target = Path(path)
    if not target.exists():
        return

    def _onerror(func: object, failed: str, _exc: object) -> None:
        with contextlib.suppress(OSError):
            os.chmod(failed, stat.S_IWRITE)
        with contextlib.suppress(OSError):
            func(failed)  # type: ignore[operator]

    shutil.rmtree(target, onerror=_onerror)
