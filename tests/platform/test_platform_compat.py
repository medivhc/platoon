"""跨平台兼容层：Windows 引号/反斜杠、PowerShell 分支、venv 路径与清理。"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from platoon import platforms


def test_posix_split_keeps_quotes_and_backslashes() -> None:
    assert platforms.split_command_line('submit --to pm "交付 登录"', windows=False) == [
        "submit",
        "--to",
        "pm",
        "交付 登录",
    ]


def test_windows_split_preserves_backslashes_in_paths() -> None:
    line = r'run "C:\Program Files\Platoon\org.yaml" --record-dir C:\work\recordings'

    assert platforms.split_command_line(line, windows=True) == [
        "run",
        r"C:\Program Files\Platoon\org.yaml",
        "--record-dir",
        r"C:\work\recordings",
    ]


def test_windows_split_keeps_powershell_command_as_one_argument() -> None:
    line = 'pwsh -NoProfile -Command "python -m pytest -q"'

    assert platforms.split_command_line(line, windows=True) == [
        "pwsh",
        "-NoProfile",
        "-Command",
        "python -m pytest -q",
    ]


def test_windows_split_reports_unbalanced_quotes() -> None:
    with pytest.raises(ValueError):
        platforms.split_command_line('submit "missing', windows=True)


def test_auto_and_direct_do_not_use_a_shell() -> None:
    assert platforms.shell_argv("python -m pytest", shell="auto") == ["python", "-m", "pytest"]
    assert platforms.shell_argv("python -m pytest", shell="direct") == ["python", "-m", "pytest"]


def test_powershell_branch_builds_a_non_interactive_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        platforms.shutil,
        "which",
        lambda name: r"C:\Program Files\PowerShell\7\pwsh.exe" if name == "pwsh" else None,
    )
    argv = platforms.shell_argv("python -m pytest", shell="powershell")

    assert argv[0].lower().endswith(("pwsh", "pwsh.exe", "powershell", "powershell.exe"))
    assert "-NoProfile" in argv
    assert argv[-2:] == ["-Command", "python -m pytest"]


def test_cmd_branch_uses_comspec_when_present(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COMSPEC", r"C:\Windows\System32\cmd.exe")

    assert platforms.shell_argv("python -m pytest", shell="cmd") == [
        r"C:\Windows\System32\cmd.exe",
        "/d",
        "/s",
        "/c",
        "python -m pytest",
    ]


def test_unknown_shell_is_rejected() -> None:
    with pytest.raises(ValueError, match=r"workspace\.shell"):
        platforms.shell_argv("python -m pytest", shell="fish")


def test_venv_paths_differ_between_windows_and_posix() -> None:
    assert platforms.venv_bin_dir(".venv", windows=True) == Path(".venv") / "Scripts"
    assert platforms.venv_bin_dir(".venv", windows=False) == Path(".venv") / "bin"
    assert platforms.venv_executable("platoon", ".venv", windows=True).name == "platoon.exe"
    assert platforms.venv_executable("platoon", ".venv", windows=False).name == "platoon"


def test_android_detection_accepts_cpython_and_termux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANDROID_ROOT", raising=False)
    monkeypatch.delenv("PREFIX", raising=False)
    monkeypatch.setattr(platforms.sys, "platform", "android")
    assert platforms.is_android() is True

    monkeypatch.setattr(platforms.sys, "platform", "linux")
    monkeypatch.setenv("ANDROID_ROOT", "/system")
    monkeypatch.setenv("PREFIX", "/data/data/com.termux/files/usr")
    assert platforms.is_android() is True

    monkeypatch.setenv("PREFIX", "/usr")
    assert platforms.is_android() is False


def test_safe_rmtree_removes_read_only_files(tmp_path: Path) -> None:
    target = tmp_path / "worktree"
    target.mkdir()
    read_only = target / "locked.txt"
    read_only.write_text("x", encoding="utf-8")
    read_only.chmod(stat.S_IREAD)

    platforms.safe_rmtree(target)

    assert not target.exists()


def test_child_env_defaults_to_utf8_without_overriding_user_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PYTHONUTF8", raising=False)
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    env = platforms.child_env({"PATH": os.environ.get("PATH", "")})
    assert env["PYTHONUTF8"] == "1"
    assert env["PYTHONIOENCODING"] == "utf-8"

    env = platforms.child_env({"PYTHONUTF8": "0", "PYTHONIOENCODING": "gbk"})
    assert env["PYTHONUTF8"] == "0"
    assert env["PYTHONIOENCODING"] == "gbk"


def test_platform_name_covers_windows_macos_linux_and_android(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(platforms, "WINDOWS", True)
    assert platforms.platform_name() == "windows"

    monkeypatch.setattr(platforms, "WINDOWS", False)
    monkeypatch.delenv("ANDROID_ROOT", raising=False)
    monkeypatch.delenv("PREFIX", raising=False)
    monkeypatch.setattr(platforms.sys, "platform", "darwin")
    assert platforms.platform_name() == "macos"

    monkeypatch.setattr(platforms.sys, "platform", "linux")
    assert platforms.platform_name() == "linux"

    monkeypatch.setenv("ANDROID_ROOT", "/system")
    monkeypatch.setenv("PREFIX", "/data/data/com.termux/files/usr")
    assert platforms.platform_name() == "android"


def test_macos_posix_branch_uses_bin_and_bash(monkeypatch: pytest.MonkeyPatch) -> None:
    assert platforms.venv_bin_dir(".venv", windows=False) == Path(".venv") / "bin"
    assert platforms.venv_executable("platoon", ".venv", windows=False) == Path(".venv") / "bin" / "platoon"
    monkeypatch.setattr(
        platforms.shutil,
        "which",
        lambda name: "/bin/bash" if name == "bash" else None,
    )

    assert platforms.shell_argv("python -m pytest | tee log", shell="bash") == [
        "/bin/bash",
        "-c",
        "python -m pytest | tee log",
    ]
