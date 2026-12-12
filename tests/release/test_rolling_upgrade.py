"""F-REL-001 滚动升级脚本的升级、自动回滚与手动回滚验证。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from platoon.platforms import is_android

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "rolling_upgrade.py"
HEALTH = "{release}/bin/platoon --version"

pytestmark = pytest.mark.skipif(
    os.name == "nt" or is_android(),
    reason="滚动升级依赖符号链接与 /bin/sh；Windows/Termux 使用单机重新安装，不做原地升级",
)


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    pythonpath = [str(REPO / "src"), str(REPO)]
    if env.get("PYTHONPATH"):
        pythonpath.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath)
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=REPO,
        env=env,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )


def _release(root: Path, node: str, version: str, *, healthy: bool = True) -> Path:
    path = root / node / "releases" / version
    binary = path / "bin" / "platoon"
    binary.parent.mkdir(parents=True, exist_ok=True)
    body = f"#!/bin/sh\necho 'platoon {version}'\n" if healthy else "#!/bin/sh\necho 'boom' >&2\nexit 1\n"
    binary.write_text(body, encoding="utf-8")
    binary.chmod(0o755)
    return path


def _point_current(root: Path, node: str, version: str) -> None:
    current = root / node / "current"
    current.parent.mkdir(parents=True, exist_ok=True)
    if current.is_symlink() or current.exists():
        current.unlink()
    os.symlink(Path("releases") / version, current, target_is_directory=True)


def _current(root: Path, node: str) -> str:
    return (root / node / "current").resolve().name


def _previous(root: Path, node: str) -> str:
    return (root / node / "previous").resolve().name


@pytest.mark.feature("F-REL-001")
@pytest.mark.mvp
def test_F_REL_001_a_rolling_upgrade_then_manual_rollback(tmp_path: Path) -> None:
    root = tmp_path / "deploy"
    for node in ("node-a", "node-b"):
        _release(root, node, "0.9.0")
        _point_current(root, node, "0.9.0")
        _release(root, node, "1.0.0")

    upgraded = _run(
        "upgrade",
        "--root",
        str(root),
        "--version",
        "1.0.0",
        "--node",
        "node-a",
        "--node",
        "node-b",
        "--no-install",
        "--health-check",
        HEALTH,
        "--json",
    )
    assert upgraded.returncode == 0, upgraded.stderr
    summary = json.loads(upgraded.stdout)
    assert summary["ok"] is True
    for node in ("node-a", "node-b"):
        assert _current(root, node) == "1.0.0"
        assert _previous(root, node) == "0.9.0"

    status = _run("status", "--root", str(root), "--health-check", HEALTH, "--json")
    assert status.returncode == 0, status.stderr
    report = json.loads(status.stdout)
    assert report["ok"] is True
    assert {item["current"] for item in report["nodes"]} == {"1.0.0"}

    rolled_back = _run(
        "rollback",
        "--root",
        str(root),
        "--health-check",
        HEALTH,
        "--json",
    )
    assert rolled_back.returncode == 0, rolled_back.stderr
    assert json.loads(rolled_back.stdout)["ok"] is True
    for node in ("node-a", "node-b"):
        assert _current(root, node) == "0.9.0"
        assert _previous(root, node) == "1.0.0"


@pytest.mark.feature("F-REL-001")
@pytest.mark.mvp
def test_F_REL_001_b_failed_health_check_rolls_back_switched_nodes(tmp_path: Path) -> None:
    root = tmp_path / "deploy"
    for node in ("node-a", "node-b"):
        _release(root, node, "0.9.0")
        _point_current(root, node, "0.9.0")
    _release(root, "node-a", "1.0.0")
    _release(root, "node-b", "1.0.0", healthy=False)

    result = _run(
        "upgrade",
        "--root",
        str(root),
        "--version",
        "1.0.0",
        "--node",
        "node-a",
        "--node",
        "node-b",
        "--no-install",
        "--health-check",
        HEALTH,
        "--json",
    )

    assert result.returncode == 1
    assert "回滚" in result.stderr
    # node-a 已切到 1.0.0，但 node-b 健康检查失败后必须把 node-a 一起回滚。
    assert _current(root, "node-a") == "0.9.0"
    assert _current(root, "node-b") == "0.9.0"
