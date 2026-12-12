#!/usr/bin/env python3
"""在全新 venv 中安装 1.0 wheel，并验证命令、运行与回放。

用法::

    python -m build
    python scripts/verify_release.py
    python scripts/verify_release.py --dist dist --json

脚本从 ``dist/`` 找到与 ``pyproject.toml`` 版本一致的 wheel，在临时 venv 中安装，然后在仓库外
执行 ``platoon --version``、``python -m platoon --version``、示例组织运行与确定性回放。
任何一步失败返回 1。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "demo"


def _version() -> str:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])


def _clean_env() -> dict[str, str]:
    env = os.environ.copy()
    for name in ("PYTHONPATH", "PYTHONHOME"):
        env.pop(name, None)
    env["PYTHONNOUSERSITE"] = "1"
    return env


def _run(args: list[str], *, cwd: Path, timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd,
        env=_clean_env(),
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def _venv_bin(root: Path, name: str) -> Path:
    directory = "Scripts" if os.name == "nt" else "bin"
    suffix = ".exe" if os.name == "nt" else ""
    return root / directory / f"{name}{suffix}"


def _detail(result: subprocess.CompletedProcess[str]) -> str:
    text = (result.stdout + result.stderr).strip()
    return text[-300:] if len(text) > 300 else text


def _find_wheel(dist: Path, version: str) -> Path:
    matches = sorted(dist.glob(f"platoon-{version}-*.whl"))
    if not matches:
        raise FileNotFoundError(f"{dist} 中没有 platoon-{version}-*.whl，请先运行 python -m build")
    return matches[-1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="验证 1.0 wheel 在全新 venv 中可安装可运行")
    parser.add_argument("--dist", type=Path, default=ROOT / "dist", help="wheel 所在目录")
    parser.add_argument("--json", action="store_true", help="向 stdout 输出 JSON 摘要")
    args = parser.parse_args(argv)

    version = _version()
    try:
        wheel = _find_wheel(args.dist.resolve(), version)
    except FileNotFoundError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    checks: list[dict[str, str]] = []
    with tempfile.TemporaryDirectory(prefix="platoon-p11-wheel-") as tmp:
        tmpdir = Path(tmp)
        venv_dir = tmpdir / "venv"
        venv.EnvBuilder(with_pip=True, clear=True).create(venv_dir)
        python = _venv_bin(venv_dir, "python")
        platoon = _venv_bin(venv_dir, "platoon")

        install = _run([str(python), "-m", "pip", "install", "--quiet", str(wheel)], cwd=tmpdir)
        checks.append(
            {
                "name": "install-wheel",
                "ok": install.returncode == 0,
                "detail": _detail(install) or "ok",
            }
        )

        version_check = _run([str(platoon), "--version"], cwd=tmpdir)
        checks.append(
            {
                "name": "console-entry",
                "ok": version_check.returncode == 0 and version_check.stdout.strip() == f"platoon {version}",
                "detail": _detail(version_check),
            }
        )

        module_check = _run([str(python), "-m", "platoon", "--version"], cwd=tmpdir)
        checks.append(
            {
                "name": "module-entry",
                "ok": module_check.returncode == 0 and module_check.stdout.strip() == f"platoon {version}",
                "detail": _detail(module_check),
            }
        )

        work = tmpdir / "smoke"
        work.mkdir()
        shutil.copy(DEMO / "org.yaml", work / "org.yaml")
        shutil.copy(DEMO / "turns.yaml", work / "turns.yaml")
        run = _run(
            [
                str(platoon),
                "run",
                "org.yaml",
                "--script",
                "turns.yaml",
                "--record-dir",
                "recordings",
                "--submit",
                "交付登录功能",
                "--acceptance",
                "可以登录",
                "--to",
                "pm",
                "--wait",
                "10",
                "--wait-state",
                "succeeded",
                "--export",
                "run.json",
                "--json",
            ],
            cwd=work,
        )
        try:
            task = json.loads(run.stdout)
        except json.JSONDecodeError:
            task = {}
        checks.append(
            {
                "name": "installed-run",
                "ok": run.returncode == 0
                and task.get("state") == "succeeded"
                and task.get("result") == {"artifact": "release-1"},
                "detail": _detail(run),
            }
        )

        replay = _run([str(platoon), "replay", "run.json", "--json"], cwd=work)
        try:
            replay_data = json.loads(replay.stdout)
        except json.JSONDecodeError:
            replay_data = {}
        checks.append(
            {
                "name": "installed-replay",
                "ok": replay.returncode == 0 and replay_data.get("verified") is True,
                "detail": _detail(replay),
            }
        )

    ok = all(check["ok"] for check in checks)
    summary = {
        "ok": ok,
        "version": version,
        "wheel": wheel.name,
        "checks": checks,
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(f"wheel: {wheel.name}")
        print(f"version: {version}")
        for check in checks:
            print(f"{'PASS' if check['ok'] else 'FAIL'} {check['name']}: {check['detail']}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
