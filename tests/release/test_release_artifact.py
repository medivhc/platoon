"""P56 发布物校验：sdist 完整性、顶层布局与版本号一致性。"""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "verify_artifact.py"
VERSION = "1.2.0"


def _run(*args: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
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
        timeout=timeout,
        check=False,
    )


def _sdist(
    tmp_path: Path,
    *,
    version: str = VERSION,
    root: str | None = None,
    pkg_version: str | None = None,
    pyproject_version: str | None = None,
    init_version: str | None = None,
    extra: dict[str, str] | None = None,
) -> Path:
    top = root or f"platoon-{version}"
    artifact = tmp_path / f"platoon-{version}.tar.gz"
    files = {
        f"{top}/PKG-INFO": (f"Metadata-Version: 2.3\nName: platoon\nVersion: {pkg_version or version}\n"),
        f"{top}/pyproject.toml": (
            f'[project]\nname = "platoon"\nversion = "{pyproject_version or version}"\n'
        ),
        f"{top}/src/platoon/__init__.py": f'__version__ = "{init_version or version}"\n',
        f"{top}/README.md": "demo\n",
    }
    files.update(extra or {})
    with tarfile.open(artifact, "w:gz") as archive:
        for name, text in files.items():
            payload = text.encode("utf-8")
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    return artifact


def test_valid_sdist_reports_integrity_and_sha256(tmp_path: Path) -> None:
    artifact = _sdist(tmp_path)

    result = _run("--artifact", str(artifact), "--json")

    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True
    assert summary["version"] == VERSION
    assert summary["sha256"] == hashlib.sha256(artifact.read_bytes()).hexdigest()
    assert {check["name"] for check in summary["checks"]} >= {
        "filename",
        "integrity",
        "layout",
        "required",
        "pkg-info",
        "pyproject",
        "package",
    }


def test_missing_tarball_returns_usage_error(tmp_path: Path) -> None:
    result = _run("--artifact", str(tmp_path / f"platoon-{VERSION}.tar.gz"))

    assert result.returncode == 2
    assert "不存在" in result.stderr
    assert "Traceback" not in result.stderr


def test_corrupted_tarball_is_rejected(tmp_path: Path) -> None:
    artifact = tmp_path / f"platoon-{VERSION}.tar.gz"
    artifact.write_bytes(b"this is not a gzip stream")

    result = _run("--artifact", str(artifact), "--json")

    assert result.returncode == 1
    assert "无法读取或已损坏" in result.stderr
    assert json.loads(result.stdout)["ok"] is False
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize(
    ("field", "expected"),
    [
        ("pkg_version", "PKG-INFO 版本不一致"),
        ("pyproject_version", "pyproject.toml 版本不一致"),
        ("init_version", "包内 __version__ 不一致"),
    ],
)
def test_inner_version_mismatch_is_rejected(tmp_path: Path, field: str, expected: str) -> None:
    artifact = _sdist(tmp_path, **{field: "0.9.0"})

    result = _run("--artifact", str(artifact))

    assert result.returncode == 1
    assert expected in result.stderr
    assert "Traceback" not in result.stderr


def test_filename_version_mismatch_is_rejected(tmp_path: Path) -> None:
    artifact = _sdist(tmp_path, version="0.9.0")

    result = _run("--artifact", str(artifact))

    assert result.returncode == 1
    assert f"platoon-{VERSION}.tar.gz" in result.stderr
    assert "filename" not in result.stdout  # 失败路径不输出 PASS 摘要


def test_top_level_directory_mismatch_is_rejected(tmp_path: Path) -> None:
    artifact = _sdist(tmp_path, root="platoon-0.9.0")

    result = _run("--artifact", str(artifact))

    assert result.returncode == 1
    assert "顶层目录不符" in result.stderr


def test_multiple_top_level_entries_are_rejected(tmp_path: Path) -> None:
    artifact = _sdist(tmp_path, extra={"stray.txt": "not under the sdist root\n"})

    result = _run("--artifact", str(artifact))

    assert result.returncode == 1
    assert "顶层目录" in result.stderr


def test_path_traversal_member_is_rejected(tmp_path: Path) -> None:
    artifact = _sdist(tmp_path, extra={"../escape.txt": "boom\n"})

    result = _run("--artifact", str(artifact))

    assert result.returncode == 1
    assert ".." in result.stderr


def test_expected_sha256_is_enforced(tmp_path: Path) -> None:
    artifact = _sdist(tmp_path)

    ok = _run("--artifact", str(artifact), "--sha256", hashlib.sha256(artifact.read_bytes()).hexdigest())
    assert ok.returncode == 0, ok.stderr

    bad = _run("--artifact", str(artifact), "--sha256", "0" * 64)
    assert bad.returncode == 1
    assert "sha256 不一致" in bad.stderr


def test_default_dist_lookup_reports_the_expected_name(tmp_path: Path) -> None:
    result = _run("--dist", str(tmp_path))

    assert result.returncode == 2
    assert f"platoon-{VERSION}.tar.gz" in result.stderr
    assert "python -m build --sdist" in result.stderr
