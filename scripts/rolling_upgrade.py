#!/usr/bin/env python3
"""Platoon 滚动升级与回滚（F-REL-001）。

部署目录约定::

    <root>/<node>/releases/<version>/     # 每个版本独立目录（或一个 venv）
    <root>/<node>/current -> releases/<version>
    <root>/<node>/previous -> releases/<version>

``upgrade`` 逐个节点安装新版本、做健康检查、原子切换 ``current``，并保留
``previous``。任一节点失败时，自动把已经切换的节点回滚到 ``previous``。
``rollback`` 手动交换 ``current`` / ``previous``，并在回滚后再次健康检查。
``status`` 输出每个节点的当前版本、上一版本和健康状态。

示例::

    python scripts/rolling_upgrade.py upgrade \
        --root /srv/platoon --version 1.0.0 \
        --wheel dist/platoon-1.0.0-py3-none-any.whl \
        --node node-a --node node-b

    python scripts/rolling_upgrade.py rollback --root /srv/platoon
    python scripts/rolling_upgrade.py status --root /srv/platoon --json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_HEALTH_CHECK = "{python} -m platoon --version"
DEFAULT_TIMEOUT_S = 60.0
MANIFEST = ".platoon-release.json"


class RolloutError(RuntimeError):
    """部署过程中可预期的失败（健康检查、缺少版本目录等）。"""


@dataclass(frozen=True)
class Node:
    name: str
    path: Path

    @property
    def releases(self) -> Path:
        return self.path / "releases"

    @property
    def current(self) -> Path:
        return self.path / "current"

    @property
    def previous(self) -> Path:
        return self.path / "previous"

    def release(self, version: str) -> Path:
        return self.releases / version


def _nodes(root: Path, names: list[str]) -> list[Node]:
    if not root.is_dir():
        raise RolloutError(f"部署根目录不存在：{root}")
    if names:
        nodes = [Node(name, root / name) for name in names]
        missing = [node.name for node in nodes if not node.path.is_dir()]
        if missing:
            raise RolloutError(f"节点目录不存在：{', '.join(missing)}")
        return nodes
    discovered = [
        Node(path.name, path)
        for path in sorted(root.iterdir())
        if path.is_dir() and not path.name.startswith(".")
    ]
    if not discovered:
        raise RolloutError(f"没有找到任何节点：{root}")
    return discovered


def _link_target(link: Path) -> Path | None:
    if not link.is_symlink():
        return None
    raw = Path(os.readlink(link))
    if not raw.is_absolute():
        raw = link.parent / raw
    return raw.resolve(strict=False)


def _replace_symlink(link: Path, target: Path | None) -> None:
    if target is None:
        if link.is_symlink() or link.exists():
            link.unlink()
        return
    link.parent.mkdir(parents=True, exist_ok=True)
    relative = os.path.relpath(target, link.parent)
    tmp = link.with_name(f".{link.name}.tmp-{os.getpid()}")
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    os.symlink(relative, tmp, target_is_directory=True)
    os.replace(tmp, link)


def switch_to(node: Node, release: Path) -> Path | None:
    """把 ``current`` 指向 release；旧目标写入 ``previous``。返回旧目标。"""
    old = _link_target(node.current)
    if old == release:
        return old
    if old is not None:
        _replace_symlink(node.previous, old)
    _replace_symlink(node.current, release)
    return old


def rollback_node(node: Node) -> Path:
    """交换 current / previous；返回回滚后的当前目标。"""
    target = _link_target(node.previous)
    if target is None:
        raise RolloutError(f"节点 {node.name} 没有可回滚的 previous")
    old_current = _link_target(node.current)
    _replace_symlink(node.current, target)
    _replace_symlink(node.previous, old_current)
    return target


def health_check(
    node: Node,
    release: Path,
    *,
    template: str,
    expected_version: str,
    timeout: float,
) -> str:
    values = {
        "node": node.name,
        "release": str(release),
        "current": str(node.current),
        "python": str(release / "bin" / "python"),
        "platoon": str(release / "bin" / "platoon"),
        "version": expected_version,
    }
    try:
        argv = shlex.split(template.format(**values))
    except (KeyError, ValueError) as exc:
        raise RolloutError(f"健康检查命令模板非法：{template!r}（{exc}）") from exc
    if not argv:
        raise RolloutError("健康检查命令为空")
    try:
        completed = subprocess.run(
            argv,
            cwd=node.path,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RolloutError(f"节点 {node.name} 健康检查无法执行：{exc}") from exc
    output = (completed.stdout + completed.stderr).strip()
    if completed.returncode != 0:
        raise RolloutError(f"节点 {node.name} 健康检查失败（退出码 {completed.returncode}）：{output[-400:]}")
    if expected_version and expected_version not in output:
        raise RolloutError(
            f"节点 {node.name} 健康检查版本不符：期望 {expected_version}，输出 {output[-200:]!r}"
        )
    return output


def install_release(node: Node, release: Path, wheel: Path, *, timeout: float) -> None:
    if release.exists():
        shutil.rmtree(release)
    release.parent.mkdir(parents=True, exist_ok=True)
    try:
        venv = subprocess.run(
            [sys.executable, "-m", "venv", str(release)],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if venv.returncode != 0:
            raise RolloutError(f"节点 {node.name} 创建虚拟环境失败：{venv.stderr.strip()}")
        pip = subprocess.run(
            [
                str(release / "bin" / "python"),
                "-m",
                "pip",
                "install",
                "--quiet",
                "--disable-pip-version-check",
                str(wheel),
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if pip.returncode != 0:
            raise RolloutError(f"节点 {node.name} 安装 wheel 失败：{pip.stderr.strip()}")
    except Exception:
        shutil.rmtree(release, ignore_errors=True)
        raise

    manifest = {
        "version": release.name,
        "wheel": wheel.name,
        "sha256": _sha256(wheel),
        "installed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    (release / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def upgrade(args: argparse.Namespace) -> dict[str, Any]:
    root = args.root.resolve()
    nodes = _nodes(root, args.node)
    version = args.version
    if not version:
        raise RolloutError("upgrade 需要 --version")
    if not args.no_install:
        if args.wheel is None:
            raise RolloutError("upgrade 需要 --wheel（或使用 --no-install 切换已暂存版本）")
        wheel = args.wheel.resolve()
        if not wheel.is_file():
            raise RolloutError(f"wheel 不存在：{wheel}")
    else:
        wheel = None

    switched: list[Node] = []
    steps: list[dict[str, Any]] = []
    try:
        for node in nodes:
            release = node.release(version)
            if not args.no_install:
                assert wheel is not None
                install_release(node, release, wheel, timeout=args.timeout)
            elif not release.is_dir():
                raise RolloutError(f"节点 {node.name} 缺少暂存版本目录：{release}")

            health = health_check(
                node,
                release,
                template=args.health_check,
                expected_version=version,
                timeout=args.timeout,
            )
            old = switch_to(node, release)
            switched.append(node)
            steps.append(
                {
                    "node": node.name,
                    "from": old.name if old is not None else None,
                    "to": version,
                    "health": health,
                }
            )
            print(f"[upgrade] {node.name}: {old.name if old else '(none)'} -> {version}", file=sys.stderr)
    except Exception as exc:
        rollback = _rollback_nodes(switched, args)
        steps.append({"rollback": rollback})
        raise RolloutError(f"滚动升级失败，已尝试回滚：{exc}；回滚结果 {rollback}") from exc

    return {"action": "upgrade", "version": version, "nodes": steps, "ok": True}


def rollback(args: argparse.Namespace) -> dict[str, Any]:
    root = args.root.resolve()
    nodes = _nodes(root, args.node)
    steps: list[dict[str, Any]] = []
    failures: list[str] = []
    for node in nodes:
        try:
            target = rollback_node(node)
            health = health_check(
                node,
                target,
                template=args.health_check,
                expected_version=target.name,
                timeout=args.timeout,
            )
            steps.append({"node": node.name, "to": target.name, "health": health, "ok": True})
            print(f"[rollback] {node.name}: -> {target.name}", file=sys.stderr)
        except Exception as exc:
            failures.append(f"{node.name}: {exc}")
            steps.append({"node": node.name, "ok": False, "error": str(exc)})
    if failures:
        raise RolloutError("回滚失败：" + "; ".join(failures))
    return {"action": "rollback", "nodes": steps, "ok": True}


def status(args: argparse.Namespace) -> dict[str, Any]:
    root = args.root.resolve()
    nodes = _nodes(root, args.node)
    items: list[dict[str, Any]] = []
    for node in nodes:
        current = _link_target(node.current)
        previous = _link_target(node.previous)
        releases = sorted(path.name for path in node.releases.iterdir()) if node.releases.is_dir() else []
        healthy = False
        detail = ""
        if current is not None:
            try:
                detail = health_check(
                    node,
                    current,
                    template=args.health_check,
                    expected_version=current.name,
                    timeout=args.timeout,
                )
                healthy = True
            except RolloutError as exc:
                detail = str(exc)
        items.append(
            {
                "node": node.name,
                "current": current.name if current is not None else None,
                "previous": previous.name if previous is not None else None,
                "releases": releases,
                "healthy": healthy,
                "detail": detail,
            }
        )
    ok = all(item["healthy"] for item in items)
    return {"action": "status", "nodes": items, "ok": ok}


def _rollback_nodes(nodes: list[Node], args: argparse.Namespace) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for node in reversed(nodes):
        try:
            target = rollback_node(node)
            health_check(
                node,
                target,
                template=args.health_check,
                expected_version=target.name,
                timeout=args.timeout,
            )
            results.append({"node": node.name, "to": target.name, "ok": True})
            print(f"[rollback] {node.name}: -> {target.name}", file=sys.stderr)
        except Exception as exc:
            results.append({"node": node.name, "ok": False, "error": str(exc)})
            print(f"[rollback] {node.name}: 失败 {exc}", file=sys.stderr)
    return results


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Platoon 滚动升级、回滚与状态检查")
    parser.add_argument("command", choices=["upgrade", "rollback", "status"])
    parser.add_argument("--root", type=Path, required=True, help="部署根目录")
    parser.add_argument("--node", action="append", default=[], help="只处理指定节点，可重复")
    parser.add_argument("--version", help="要升级到的版本（upgrade 必填）")
    parser.add_argument("--wheel", type=Path, help="platoon wheel 路径")
    parser.add_argument("--no-install", action="store_true", help="不安装，只切换已暂存的版本目录")
    parser.add_argument(
        "--health-check",
        default=DEFAULT_HEALTH_CHECK,
        help=f"健康检查命令模板，默认 {DEFAULT_HEALTH_CHECK!r}",
    )
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S, help="单步超时秒数")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "upgrade":
            result = upgrade(args)
        elif args.command == "rollback":
            result = rollback(args)
        else:
            result = status(args)
    except RolloutError as exc:
        print(f"rollout failed: {exc}", file=sys.stderr)
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("ok" if result.get("ok") else "degraded")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
