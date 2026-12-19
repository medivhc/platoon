"""跨平台交付物守护：文档、CI 矩阵、PowerShell 脚本与纯 Python 包。"""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def test_platforms_document_covers_install_limits_and_differences() -> None:
    text = (REPO / "docs" / "PLATFORMS.md").read_text(encoding="utf-8")

    for needle in (
        "Windows",
        "macOS",
        "Android",
        "Termux",
        "install.ps1",
        "install.sh",
        "workspace.shell",
        "PLATOON_API_TOKEN",
        "已知限制",
    ):
        assert needle in text, f"PLATFORMS.md 缺少：{needle}"


def test_readme_links_the_platform_guide() -> None:
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    assert "docs/PLATFORMS.md" in readme


def test_ci_runs_windows_macos_and_android_arm64() -> None:
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    assert "os: [ubuntu-latest, windows-latest, macos-latest]" in ci
    assert "windows-latest" in ci
    assert "macos-latest" in ci
    assert "termux/termux-docker:aarch64" in ci
    assert "android" in ci.lower()


def test_powershell_entrypoints_exist() -> None:
    for relative in (
        "install.ps1",
        "scripts/_common.ps1",
        "scripts/launch.ps1",
        "scripts/demo.ps1",
        "scripts/clean.ps1",
        "scripts/check.ps1",
    ):
        assert (REPO / relative).is_file(), f"缺少 {relative}"


def test_package_has_no_compiled_native_extensions() -> None:
    package = REPO / "src" / "platoon"
    native = [
        path
        for path in package.rglob("*")
        if path.suffix.lower() in {".so", ".pyd", ".dll", ".dylib"} and "__pycache__" not in path.parts
    ]
    assert native == [], f"纯 Python 包不应包含原生扩展：{native}"
