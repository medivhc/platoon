#!/usr/bin/env python3
"""校验 1.0 发布版本元数据是否一致。

检查三处版本号：

- ``pyproject.toml`` 的 ``project.version``
- ``src/platoon/__init__.py`` 的 ``__version__``
- ``CHANGELOG.md`` 最新一条版本标题

用法::

    python tools/check_version.py
    python tools/check_version.py --root /path/to/repo

一致时输出 ``version: x.y.z`` 并返回 0；否则列出各来源的版本并返回 1。
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
_INIT_VERSION_RE = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)
_CHANGELOG_VERSION_RE = re.compile(r"^##\s+\[?(\d+\.\d+\.\d+)\]?", re.MULTILINE)
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")


def _project_version(root: Path) -> str:
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])


def _package_version(root: Path) -> str:
    text = (root / "src" / "platoon" / "__init__.py").read_text(encoding="utf-8")
    match = _INIT_VERSION_RE.search(text)
    if match is None:
        raise ValueError("src/platoon/__init__.py 中找不到 __version__")
    return match.group(1)


def _changelog_version(root: Path) -> str:
    text = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    match = _CHANGELOG_VERSION_RE.search(text)
    if match is None:
        raise ValueError("CHANGELOG.md 中找不到形如 ## [1.0.0] 的版本标题")
    return match.group(1)


def check(root: Path) -> list[str]:
    """返回错误列表；空列表表示版本一致。"""
    sources: dict[str, str] = {}
    for name, reader in (
        ("pyproject.toml", _project_version),
        ("src/platoon/__init__.py", _package_version),
        ("CHANGELOG.md", _changelog_version),
    ):
        try:
            sources[name] = reader(root)
        except (OSError, KeyError, ValueError) as exc:
            return [f"{name}: {exc}"]

    versions = set(sources.values())
    problems: list[str] = []
    if len(versions) != 1:
        problems.append("版本不一致：")
        problems.extend(f"  {name}: {version}" for name, version in sources.items())
    for name, version in sources.items():
        if not _SEMVER_RE.match(version):
            problems.append(f"{name}: 版本号不是 x.y.z：{version}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验项目、包与 CHANGELOG 的版本一致性")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="仓库根目录")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    problems = check(root)
    if problems:
        for problem in problems:
            print(problem, file=sys.stdout)
        return 1

    version = _project_version(root)
    print(f"version: {version}")
    print("sources: pyproject.toml, src/platoon/__init__.py, CHANGELOG.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
