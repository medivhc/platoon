#!/usr/bin/env python3
"""校验发布 tarball（sdist）的完整性与版本一致性。

用法::

    python -m build --sdist
    python scripts/verify_artifact.py
    python scripts/verify_artifact.py --dist dist --json
    python scripts/verify_artifact.py --artifact dist/platoon-1.1.0.tar.gz

脚本默认从 ``dist/`` 找到与 ``pyproject.toml`` 版本一致的 sdist，然后检查：

1. 文件名、``PKG-INFO``、``pyproject.toml`` 与 ``src/platoon/__init__.py`` 的版本一致；
2. gzip/tar 可完整读取，成员路径不含绝对路径、盘符或 ``..``；
3. 归档只有一个顶层目录，且名为 ``platoon-<version>``；
4. ``PKG-INFO`` 存在且 ``Name`` / ``Version`` 合法；
5. 可选 ``--sha256`` 与产物实际哈希一致。

任一项失败返回 1；找不到产物返回 2。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tarfile
import tomllib
from email.parser import Parser
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
NAME = "platoon"
REQUIRED_FILES = ("PKG-INFO", "pyproject.toml", "src/platoon/__init__.py")


class ArtifactError(RuntimeError):
    """产物缺失或无法定位（用法错误）。"""


def _project_version() -> str:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _clean_member(name: str) -> str:
    while name.startswith("./"):
        name = name[2:]
    return name


def _member_error(name: str) -> str | None:
    parts = Path(name).parts
    if not name or name.startswith("/"):
        return f"成员路径非法：{name!r}"
    if re.match(r"^[A-Za-z]:", name):
        return f"成员路径含盘符：{name!r}"
    if ".." in parts:
        return f"成员路径含 ..：{name!r}"
    return None


def _read_archive(artifact: Path) -> dict[str, bytes]:
    """完整读取归档并返回 成员名 -> 内容；读取过程同时触发 gzip CRC 校验。"""
    contents: dict[str, bytes] = {}
    try:
        with tarfile.open(artifact, "r:gz") as archive:
            for member in archive:
                name = _clean_member(member.name)
                problem = _member_error(name)
                if problem is not None:
                    raise ValueError(problem)
                if member.isdir():
                    continue
                if not member.isfile():
                    raise ValueError(f"成员类型不受支持：{name!r}")
                handle = archive.extractfile(member)
                if handle is None:
                    raise ValueError(f"成员无法读取：{name!r}")
                chunks: list[bytes] = []
                while True:
                    chunk = handle.read(1024 * 1024)
                    if not chunk:
                        break
                    chunks.append(chunk)
                contents[name] = b"".join(chunks)
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise ValueError(f"tarball 无法读取或已损坏：{exc}") from exc
    if not contents:
        raise ValueError("tarball 为空")
    return contents


def _single_root(names: list[str], expected: str) -> None:
    roots = {name.split("/", 1)[0] for name in names}
    if len(roots) != 1:
        raise ValueError(f"tarball 应只有一个顶层目录，实际为：{sorted(roots)}")
    root = next(iter(roots))
    if root != expected:
        raise ValueError(f"顶层目录不符：期望 {expected!r}，实际 {root!r}")
    for name in names:
        if "/" not in name:
            raise ValueError(f"顶层目录下出现了散落文件：{name!r}")


def _check_pkg_info(contents: dict[str, bytes], version: str) -> None:
    raw = contents.get(f"{NAME}-{version}/PKG-INFO")
    if raw is None:
        raise ValueError("缺少 PKG-INFO")
    metadata = Parser().parsestr(raw.decode("utf-8", errors="replace"))
    name = (metadata.get("Name") or "").strip()
    pkg_version = (metadata.get("Version") or "").strip()
    if name != NAME:
        raise ValueError(f"PKG-INFO 名称不符：期望 {NAME!r}，实际 {name!r}")
    if pkg_version != version:
        raise ValueError(f"PKG-INFO 版本不一致：期望 {version}，实际 {pkg_version}")


def _check_pyproject(contents: dict[str, bytes], version: str) -> None:
    raw = contents.get(f"{NAME}-{version}/pyproject.toml")
    if raw is None:
        raise ValueError("缺少 pyproject.toml")
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"tarball 内 pyproject.toml 无法解析：{exc}") from exc
    project = data.get("project", {})
    if project.get("name") != NAME:
        raise ValueError(f"pyproject.toml 名称不符：{project.get('name')!r}")
    if str(project.get("version")) != version:
        raise ValueError(f"pyproject.toml 版本不一致：期望 {version}，实际 {project.get('version')!r}")


def _check_package(contents: dict[str, bytes], version: str) -> None:
    raw = contents.get(f"{NAME}-{version}/src/platoon/__init__.py")
    if raw is None:
        raise ValueError("缺少 src/platoon/__init__.py")
    match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', raw.decode("utf-8"), re.MULTILINE)
    if match is None:
        raise ValueError("src/platoon/__init__.py 中没有 __version__")
    if match.group(1) != version:
        raise ValueError(f"包内 __version__ 不一致：期望 {version}，实际 {match.group(1)}")


def _locate(dist: Path, version: str) -> Path:
    artifact = dist / f"{NAME}-{version}.tar.gz"
    if not artifact.is_file():
        raise ArtifactError(f"{dist} 中没有 {artifact.name}，请先运行 python -m build --sdist")
    return artifact


def verify(artifact: Path, *, version: str, expected_sha256: str | None = None) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    digest = _sha256(artifact)

    def run(name: str, func: Any) -> None:
        try:
            func()
        except ValueError as exc:
            checks.append({"name": name, "ok": False, "detail": str(exc)})
            raise
        checks.append({"name": name, "ok": True, "detail": "ok"})

    checks.append(
        {
            "name": "filename",
            "ok": artifact.name == f"{NAME}-{version}.tar.gz",
            "detail": artifact.name
            if artifact.name == f"{NAME}-{version}.tar.gz"
            else f"期望 {NAME}-{version}.tar.gz，实际 {artifact.name}",
        }
    )
    if not checks[-1]["ok"]:
        raise ValueError(str(checks[-1]["detail"]))

    contents = _read_archive(artifact)
    checks.append({"name": "integrity", "ok": True, "detail": f"{len(contents)} 个文件可读"})

    run("layout", lambda: _single_root(list(contents), f"{NAME}-{version}"))
    for required in REQUIRED_FILES:
        path = f"{NAME}-{version}/{required}"
        if path not in contents:
            checks.append({"name": "required", "ok": False, "detail": f"缺少 {required}"})
            raise ValueError(f"缺少 {required}")
    checks.append({"name": "required", "ok": True, "detail": ", ".join(REQUIRED_FILES)})
    run("pkg-info", lambda: _check_pkg_info(contents, version))
    run("pyproject", lambda: _check_pyproject(contents, version))
    run("package", lambda: _check_package(contents, version))

    if expected_sha256 is not None:
        wanted = expected_sha256.lower()
        ok = digest == wanted
        checks.append(
            {
                "name": "sha256",
                "ok": ok,
                "detail": "ok" if ok else f"期望 {wanted}，实际 {digest}",
            }
        )
        if not ok:
            raise ValueError(f"sha256 不一致：期望 {wanted}，实际 {digest}")

    return {
        "ok": True,
        "version": version,
        "artifact": str(artifact),
        "sha256": digest,
        "files": len(contents),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验 Platoon sdist 的完整性与版本一致性")
    parser.add_argument("--dist", type=Path, default=ROOT / "dist", help="产物目录")
    parser.add_argument("--artifact", type=Path, help="显式指定 tarball；默认在 --dist 中按版本查找")
    parser.add_argument("--version", help="期望版本；默认读取 pyproject.toml")
    parser.add_argument("--sha256", help="期望的 SHA-256；提供时额外校验")
    parser.add_argument("--json", action="store_true", help="向 stdout 输出 JSON 摘要")
    args = parser.parse_args(argv)

    version = args.version or _project_version()
    try:
        artifact = args.artifact.resolve() if args.artifact else _locate(args.dist.resolve(), version)
        if not artifact.is_file():
            raise ArtifactError(f"tarball 不存在：{artifact}")
        summary = verify(artifact, version=version, expected_sha256=args.sha256)
    except ArtifactError as exc:
        print(f"artifact error: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"artifact invalid: {exc}", file=sys.stderr)
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"artifact: {summary['artifact']}")
        print(f"version: {summary['version']}")
        print(f"sha256: {summary['sha256']}")
        for check in summary["checks"]:
            print(f"PASS {check['name']}: {check['detail']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
