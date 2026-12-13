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


@pytest.mark.feature("F-REL-001")
def test_F_REL_001_c_first_upgrade_has_no_previous_and_rollback_is_refused(tmp_path: Path) -> None:
    """首次上线没有旧版本：允许切换，但 rollback 必须明确拒绝而不是制造空链接。"""
    root = tmp_path / "deploy"
    _release(root, "node-a", "1.0.0")

    upgraded = _run(
        "upgrade",
        "--root",
        str(root),
        "--version",
        "1.0.0",
        "--node",
        "node-a",
        "--no-install",
        "--health-check",
        HEALTH,
        "--json",
    )

    assert upgraded.returncode == 0, upgraded.stderr
    assert _current(root, "node-a") == "1.0.0"
    assert not (root / "node-a" / "previous").is_symlink()

    rolled_back = _run("rollback", "--root", str(root), "--health-check", HEALTH, "--json")

    assert rolled_back.returncode == 1
    assert "没有可回滚的 previous" in rolled_back.stderr
    assert _current(root, "node-a") == "1.0.0"


@pytest.mark.feature("F-REL-001")
def test_F_REL_001_d_missing_staged_release_rolls_back_earlier_nodes(tmp_path: Path) -> None:
    """第二个节点缺少暂存目录时，已切换的第一个节点必须回到旧版本。"""
    root = tmp_path / "deploy"
    for node in ("node-a", "node-b"):
        _release(root, node, "0.9.0")
        _point_current(root, node, "0.9.0")
    _release(root, "node-a", "1.0.0")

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
    assert "缺少暂存版本目录" in result.stderr
    for node in ("node-a", "node-b"):
        assert _current(root, node) == "0.9.0"
    # node-a 的 1.0.0 被写入 previous，便于人工排查。
    assert _previous(root, "node-a") == "1.0.0"


@pytest.mark.feature("F-REL-001")
def test_F_REL_001_e_status_reports_a_dangling_current_without_traceback(tmp_path: Path) -> None:
    """current 指向已删除版本时，status 应降级为 unhealthy 而不是抛 traceback。"""
    root = tmp_path / "deploy"
    _release(root, "node-a", "0.9.0")
    _point_current(root, "node-a", "1.0.0")  # releases/1.0.0 不存在

    result = _run("status", "--root", str(root), "--health-check", HEALTH, "--json")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    report = json.loads(result.stdout)
    assert report["ok"] is False
    node = report["nodes"][0]
    assert node["healthy"] is False
    assert "健康检查无法执行" in node["detail"]


@pytest.mark.feature("F-REL-001")
def test_F_REL_001_f_rollback_reports_nodes_without_previous_but_keeps_others(tmp_path: Path) -> None:
    """部分节点可回滚、部分节点没有 previous 时，成功的节点仍应完成回滚并统一报错。"""
    root = tmp_path / "deploy"
    for node in ("node-a", "node-b"):
        _release(root, node, "0.9.0")
        _release(root, node, "1.0.0")
        _point_current(root, node, "1.0.0")
    os.symlink(Path("releases") / "0.9.0", root / "node-a" / "previous", target_is_directory=True)

    result = _run("rollback", "--root", str(root), "--health-check", HEALTH, "--json")

    assert result.returncode == 1
    assert "node-b" in result.stderr
    assert _current(root, "node-a") == "0.9.0"
    assert _current(root, "node-b") == "1.0.0"
