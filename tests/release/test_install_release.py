"""W17 一键安装、安装后 smoke 与 release notes 守护。"""

from __future__ import annotations

import functools
import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from tests.support.cli import project_version, run_command

REPO = Path(__file__).resolve().parents[2]
SMOKE = REPO / "scripts" / "smoke_e2e.py"
INSTALL = REPO / "install.sh"
BOOTSTRAP = REPO / "scripts" / "bootstrap_pip.sh"
EXPECTED_VERSION = "1.2.1"
RELEASE_NOTES = REPO / "docs" / "release-notes" / f"v{EXPECTED_VERSION}.md"
EXPECTED_PHASES = ["init", "turn", "task", "replay"]


def _project_version() -> str:
    return project_version()


@functools.lru_cache(maxsize=1)
def _network_available() -> bool:
    """离线沙箱没有网络：跳过依赖真实网络/uv 的 pip bootstrap 回归。"""
    if os.environ.get("PLATOON_SKIP_NETWORK_TESTS") == "1":
        return False
    if shutil.which("uv") is not None:
        return True
    try:
        with socket.create_connection(("bootstrap.pypa.io", 443), timeout=2):
            return True
    except OSError:
        return False


requires_pip_bootstrap_env = pytest.mark.skipif(
    not _network_available(),
    reason="离线沙箱：pip bootstrap 回归需要真实网络或 uv；设置 PLATOON_SKIP_NETWORK_TESTS=1 可显式跳过",
)


def _run(args: list[str], *, timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return run_command(args, cwd=REPO, timeout=timeout)


@pytest.mark.skipif(
    os.name == "nt",
    reason="检查 POSIX install.sh 的 bash 语法与可执行位；Windows 使用 install.ps1",
)
def test_install_script_is_executable_and_wires_venv_pip_entry_and_smoke() -> None:
    assert INSTALL.is_file(), "缺少仓库根目录的一键安装脚本 install.sh"
    assert os.access(INSTALL, os.X_OK), "install.sh 必须可执行"
    text = INSTALL.read_text(encoding="utf-8")

    for fragment in (
        "-m venv --without-pip",
        "scripts/bootstrap_pip.sh",
        "pip install",
        "platoon --version",
        "scripts/smoke_e2e.py",
        "--no-smoke",
        "--reuse",
        "--wheel",
        "trap _on_error ERR",
    ):
        assert fragment in text, f"install.sh 缺少关键步骤：{fragment}"

    syntax = _run(["bash", "-n", str(INSTALL)])
    assert syntax.returncode == 0, syntax.stderr


def _venv_without_pip(tmp_path: Path) -> Path:
    venv = tmp_path / "venv"
    created = _run([sys.executable, "-m", "venv", "--without-pip", str(venv)])
    assert created.returncode == 0, created.stderr
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _write_fake_uv(path: Path, *, succeed: bool) -> None:
    if succeed:
        body = """#!/usr/bin/env bash
set -euo pipefail
[ "${1:-}" = "pip" ] && [ "${2:-}" = "install" ] || exit 2
shift 2
python_bin=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --python) python_bin="$2"; shift 2 ;;
    *) shift ;;
  esac
done
[ -n "$python_bin" ] || exit 2
site="$("$python_bin" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
mkdir -p "$site/pip"
: > "$site/pip/__init__.py"
printf 'print("pip 99.0 (fake uv)")\\n' > "$site/pip/__main__.py"
"""
    else:
        body = """#!/usr/bin/env bash
echo "simulated uv failure" >&2
exit 1
"""
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


def _write_fake_get_pip(path: Path) -> None:
    path.write_text(
        """import pathlib
import sysconfig

site = pathlib.Path(sysconfig.get_paths()["purelib"])
package = site / "pip"
package.mkdir(parents=True, exist_ok=True)
(package / "__init__.py").write_text("")
(package / "__main__.py").write_text('print("pip 99.0 (fake get-pip)")\\n')
""",
        encoding="utf-8",
    )


def _run_bootstrap(
    venv_python: Path, *, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    merged.update(env or {})
    return subprocess.run(
        ["bash", str(BOOTSTRAP), str(venv_python)],
        cwd=REPO,
        env=merged,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )


@pytest.mark.skipif(
    os.name == "nt",
    reason="bootstrap_pip.sh 是 POSIX shell；Windows 使用 install.ps1",
)
def test_pip_bootstrap_script_is_executable_and_requires_a_venv_python() -> None:
    assert BOOTSTRAP.is_file(), "缺少 scripts/bootstrap_pip.sh"
    assert os.access(BOOTSTRAP, os.X_OK), "bootstrap_pip.sh 必须可执行"

    syntax = _run(["bash", "-n", str(BOOTSTRAP)])
    assert syntax.returncode == 0, syntax.stderr

    usage = _run(["bash", str(BOOTSTRAP)])
    assert usage.returncode == 2
    assert "用法" in usage.stderr


@requires_pip_bootstrap_env
@pytest.mark.skipif(
    os.name == "nt",
    reason="bootstrap_pip.sh 是 POSIX shell；Windows 使用 install.ps1",
)
def test_pip_bootstrap_prefers_uv_and_does_not_need_ensurepip(tmp_path: Path) -> None:
    venv_python = _venv_without_pip(tmp_path)
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    _write_fake_uv(fake_bin / "uv", succeed=True)

    result = _run_bootstrap(
        venv_python,
        env={"PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}"},
    )

    assert result.returncode == 0, result.stderr
    assert "uv pip" in result.stdout
    assert "get-pip.py" not in result.stdout
    assert _run([str(venv_python), "-m", "pip", "--version"]).returncode == 0


@requires_pip_bootstrap_env
@pytest.mark.skipif(
    os.name == "nt",
    reason="bootstrap_pip.sh 是 POSIX shell；Windows 使用 install.ps1",
)
def test_pip_bootstrap_falls_back_to_get_pip_when_uv_fails(tmp_path: Path) -> None:
    venv_python = _venv_without_pip(tmp_path)
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    _write_fake_uv(fake_bin / "uv", succeed=False)
    fake_get_pip = tmp_path / "get-pip.py"
    _write_fake_get_pip(fake_get_pip)

    result = _run_bootstrap(
        venv_python,
        env={
            "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
            "PLATOON_GET_PIP_URL": fake_get_pip.as_uri(),
        },
    )

    assert result.returncode == 0, result.stderr
    assert "uv pip 引导 pip 失败" in result.stderr
    assert "get-pip.py" in result.stdout
    assert _run([str(venv_python), "-m", "pip", "--version"]).returncode == 0


@pytest.mark.skipif(
    os.name == "nt",
    reason="bootstrap_pip.sh 是 POSIX shell；Windows 使用 install.ps1",
)
def test_pip_bootstrap_reports_an_actionable_error_when_all_paths_fail(tmp_path: Path) -> None:
    venv_python = _venv_without_pip(tmp_path)
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    _write_fake_uv(fake_bin / "uv", succeed=False)
    missing = tmp_path / "missing-get-pip.py"

    result = _run_bootstrap(
        venv_python,
        env={
            "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
            "PLATOON_GET_PIP_URL": missing.as_uri(),
        },
    )

    assert result.returncode != 0
    assert "下载 get-pip.py 失败" in result.stderr
    assert "uv" in result.stderr
    assert "Traceback" not in result.stderr


def _last_json(text: str) -> dict[str, object]:
    lines = [line for line in text.splitlines() if line.strip()]
    assert lines, "安装脚本没有输出 JSON"
    return json.loads(lines[-1])


@requires_pip_bootstrap_env
@pytest.mark.skipif(
    os.name == "nt",
    reason="复用 POSIX install.sh 创建的 venv；Windows 使用 install.ps1",
)
def test_install_script_reuses_an_existing_venv_without_reinstalling(tmp_path: Path) -> None:
    """首次安装后，``--reuse`` 跳过 pip、不再要求系统 Python，入口仍可直接使用。

    首次安装使用一个模拟 uv 管理 Python 3.12 的解释器：普通 ``-m venv``（内部
    ensurepip）退出 1，只有 ``--without-pip`` 可用。install.sh 必须绕过 ensurepip，
    改用 uv pip / get-pip.py 引导，而不是直接中断。
    """
    broken = tmp_path / "python-ensurepip-broken"
    broken.write_text(
        f"""#!/usr/bin/env bash
set -e
if [ "${{1:-}}" = "-m" ] && [ "${{2:-}}" = "venv" ]; then
  case " $* " in
    *" --without-pip "*) ;;
    *)
      echo "simulated ensurepip failure" >&2
      exit 1
      ;;
  esac
fi
exec {shlex.quote(sys.executable)} "$@"
""",
        encoding="utf-8",
    )
    broken.chmod(0o755)

    venv = tmp_path / "venv"
    first = _run(
        [str(INSTALL), "--venv", str(venv), "--python", str(broken), "--no-smoke", "--json"],
        timeout=300,
    )
    assert first.returncode == 0, _last_json(first.stdout) if first.stdout else first.stderr
    assert _last_json(first.stdout)["reuse"] is False
    assert "引导 pip" in first.stderr
    assert "simulated ensurepip failure" not in first.stderr

    second = _run(
        [str(INSTALL), "--venv", str(venv), "--reuse", "--no-smoke", "--json"],
        timeout=120,
    )
    assert second.returncode == 0, second.stderr
    summary = _last_json(second.stdout)
    assert summary["ok"] is True
    assert summary["reuse"] is True
    assert "跳过 pip 安装" in second.stderr

    version = _run([str(venv / "bin" / "platoon"), "--version"])
    assert version.returncode == 0, version.stderr
    assert version.stdout.strip() == f"platoon {_project_version()}"


@pytest.mark.skipif(
    os.name == "nt",
    reason="检查 POSIX install.sh 的错误提示；Windows 使用 install.ps1",
)
def test_install_script_reuse_without_a_venv_fails_with_an_actionable_message(tmp_path: Path) -> None:
    """``--reuse`` 找不到已安装 venv 时退出码非 0，并提示先安装或去掉参数。"""
    missing = tmp_path / "missing"
    result = _run(
        [str(INSTALL), "--venv", str(missing), "--reuse", "--no-smoke", "--json"],
        timeout=120,
    )
    assert result.returncode != 0
    assert "无法复用 venv" in result.stderr
    assert "--reuse" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.skipif(
    os.name == "nt",
    reason="检查 POSIX install.sh 的错误提示；Windows 使用 install.ps1",
)
def test_install_script_reuse_rejects_a_venv_without_the_platoon_entry(tmp_path: Path) -> None:
    """``--reuse`` 只接受完整安装过的 venv；只有 python、没有入口时给出重装提示。"""
    venv_python = _venv_without_pip(tmp_path)
    venv = venv_python.parent.parent

    result = _run(
        [str(INSTALL), "--venv", str(venv), "--reuse", "--no-smoke", "--json"],
        timeout=120,
    )

    assert result.returncode != 0
    assert "无法复用 venv" in result.stderr
    assert "platoon" in result.stderr
    assert "--reuse" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.skipif(
    os.name == "nt",
    reason="检查 POSIX install.sh 的错误提示；Windows 使用 install.ps1",
)
def test_install_script_fails_fast_when_venv_module_is_missing(tmp_path: Path) -> None:
    """issue #52：缺 python3-venv 时在创建目录前失败，并给出对应系统的安装命令。"""
    fake = tmp_path / "python-missing-venv"
    fake.write_text(
        f"""#!/usr/bin/env bash
set -e
if [ "${{1:-}}" = "-c" ] && [[ "${{2:-}}" == *"import venv"* ]]; then
  echo "ModuleNotFoundError: No module named 'venv'" >&2
  exit 1
fi
if [ "${{1:-}}" = "-m" ] && [ "${{2:-}}" = "venv" ]; then
  echo "No module named venv" >&2
  exit 1
fi
exec {shlex.quote(sys.executable)} "$@"
""",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    venv = tmp_path / "venv"

    result = _run(
        [str(INSTALL), "--venv", str(venv), "--python", str(fake), "--no-smoke"],
        timeout=60,
    )

    assert result.returncode != 0
    assert not venv.exists(), "缺 venv 时不应留下半成品目录"
    assert "无法创建 Python 虚拟环境" in result.stderr
    assert "python3-venv" in result.stderr
    assert "apt install" in result.stderr or "dnf install" in result.stderr
    assert "请检查网络" not in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.skipif(
    os.name == "nt",
    reason="检查 POSIX install.sh 的错误提示；Windows 使用 install.ps1",
)
def test_install_script_reports_venv_command_failure_without_network_hint(tmp_path: Path) -> None:
    """前置探测通过但 ``python -m venv`` 仍失败时，也要立即中止并保留 OS 提示。"""
    fake = tmp_path / "python-venv-command-fails"
    fake.write_text(
        f"""#!/usr/bin/env bash
set -e
if [ "${{1:-}}" = "-m" ] && [ "${{2:-}}" = "venv" ]; then
  echo "The virtual environment was not created successfully because ensurepip is not available." >&2
  echo "apt install python3.12-venv" >&2
  exit 1
fi
exec {shlex.quote(sys.executable)} "$@"
""",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    venv = tmp_path / "venv"

    result = _run(
        [str(INSTALL), "--venv", str(venv), "--python", str(fake), "--no-smoke"],
        timeout=60,
    )

    assert result.returncode != 0
    assert "无法创建 Python 虚拟环境" in result.stderr
    assert "python3-venv" in result.stderr
    assert "请检查网络" not in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.skipif(
    os.name == "nt",
    reason="检查 POSIX install.sh 的错误提示；Windows 使用 install.ps1",
)
def test_install_script_venv_preflight_long_run_fail_fast_is_consistent(tmp_path: Path) -> None:
    """P85 新接口长稳回归：多轮 venv/ensurepip 探测失败路径均稳定 fail-fast 且无残留。"""
    repo_python = shlex.quote(sys.executable)
    missing_venv = tmp_path / "python-missing-venv"
    missing_venv.write_text(
        f"""#!/usr/bin/env bash
set -e
if [ "${{1:-}}" = "-c" ] && [[ "${{2:-}}" == *"import venv"* ]]; then
  echo "ModuleNotFoundError: No module named 'venv'" >&2
  exit 1
fi
if [ "${{1:-}}" = "-m" ] && [ "${{2:-}}" = "venv" ]; then
  echo "venv command must not run when the venv probe fails" >&2
  exit 99
fi
exec {repo_python} "$@"
""",
        encoding="utf-8",
    )
    missing_venv.chmod(0o755)

    broken_venv_cmd = tmp_path / "python-venv-command-fails"
    broken_venv_cmd.write_text(
        f"""#!/usr/bin/env bash
set -e
if [ "${{1:-}}" = "-c" ] && [[ "${{2:-}}" == *"import ensurepip"* ]]; then
  exit 0
fi
if [ "${{1:-}}" = "-m" ] && [ "${{2:-}}" = "venv" ]; then
  echo "ensurepip missing while creating venv" >&2
  exit 1
fi
exec {repo_python} "$@"
""",
        encoding="utf-8",
    )
    broken_venv_cmd.chmod(0o755)

    missing_ensurepip = tmp_path / "python-missing-ensurepip"
    missing_ensurepip.write_text(
        f"""#!/usr/bin/env bash
set -e
if [ "${{1:-}}" = "-c" ] && [[ "${{2:-}}" == *"import ensurepip"* ]]; then
  exit 1
fi
if [ "${{1:-}}" = "-m" ] && [ "${{2:-}}" = "venv" ]; then
  echo "no pip in venv" >&2
  exit 1
fi
exec {repo_python} "$@"
""",
        encoding="utf-8",
    )
    missing_ensurepip.chmod(0o755)

    fake_pythons = (missing_venv, broken_venv_cmd, missing_ensurepip)
    cycles = 12
    for index in range(cycles):
        fake = fake_pythons[index % len(fake_pythons)]
        venv = tmp_path / f"venv-{index}"
        result = _run(
            [str(INSTALL), "--venv", str(venv), "--python", str(fake), "--no-smoke"],
            timeout=60,
        )

        assert result.returncode != 0, index
        assert not venv.exists(), f"失败轮次 {index} 不应留下半成品目录"
        assert "无法创建 Python 虚拟环境" in result.stderr
        assert "修复后重试 ./install.sh" in result.stderr
        assert "Traceback" not in result.stderr
        assert "请检查网络" not in result.stderr
        if fake is missing_ensurepip:
            assert "没有 ensurepip" in result.stdout
            assert "bootstrap_pip.sh" in result.stdout


@pytest.mark.skipif(
    os.name == "nt",
    reason="检查 POSIX install.sh 的错误提示；Windows 使用 install.ps1",
)
@pytest.mark.parametrize("option", ["--venv", "--python", "--wheel", "--report"])
def test_install_script_requires_a_value_for_path_options(tmp_path: Path, option: str) -> None:
    """安装器选项缺少值时必须在创建 venv 前失败，而不是把它当成下一个参数。"""
    result = _run([str(INSTALL), option], timeout=60)

    assert result.returncode != 0
    assert f"{option} 缺少" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.skipif(
    os.name == "nt",
    reason="检查 POSIX install.sh 的错误提示；Windows 使用 install.ps1",
)
@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--dev"], "--wheel 与 --dev 不能同时使用"),
        (["--reuse"], "--reuse 与 --wheel 不能同时使用"),
    ],
)
def test_install_script_rejects_conflicting_wheel_options(
    tmp_path: Path, extra: list[str], message: str
) -> None:
    wheel = tmp_path / "platoon-1.0.0-py3-none-any.whl"
    wheel.write_text("", encoding="utf-8")

    result = _run(
        [str(INSTALL), "--python", sys.executable, "--wheel", str(wheel), *extra, "--no-smoke"],
        timeout=60,
    )

    assert result.returncode != 0
    assert message in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.skipif(
    os.name == "nt",
    reason="检查 POSIX install.sh 的错误提示；Windows 使用 install.ps1",
)
def test_install_script_rejects_a_missing_wheel_path(tmp_path: Path) -> None:
    missing = tmp_path / "missing.whl"

    result = _run(
        [str(INSTALL), "--python", sys.executable, "--wheel", str(missing), "--no-smoke"],
        timeout=60,
    )

    assert result.returncode != 0
    assert "wheel 不存在" in result.stderr
    assert "Traceback" not in result.stderr


def test_release_notes_cover_install_highlights_and_boundaries() -> None:
    assert RELEASE_NOTES.is_file(), f"缺少 v{EXPECTED_VERSION} release notes"
    text = RELEASE_NOTES.read_text(encoding="utf-8")

    for fragment in (
        f"Platoon v{EXPECTED_VERSION}",
        f"v{EXPECTED_VERSION}",
        "./install.sh",
        "smoke",
        "Python 3.11",
        "已知边界",
        "release-checklist.md",
    ):
        assert fragment in text, f"release notes 缺少：{fragment}"


def test_smoke_e2e_runs_init_turn_task_replay_and_emits_json() -> None:
    result = _run([sys.executable, str(SMOKE), "--source", "--json"])

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True
    assert [phase["name"] for phase in summary["phases"]] == EXPECTED_PHASES
    assert all(phase["ok"] for phase in summary["phases"])
    assert summary["task"]["id"] == "t1"
    assert summary["task"]["state"] == "succeeded"
    assert summary["task"]["result"] == {"artifact": "release-1"}
    assert summary["replay"]["verified"] is True


def test_smoke_e2e_writes_a_markdown_report(tmp_path: Path) -> None:
    report = tmp_path / "w17-install-smoke.md"
    result = _run([sys.executable, str(SMOKE), "--source", "--report", str(report), "--json"])

    assert result.returncode == 0, result.stdout + result.stderr
    text = report.read_text(encoding="utf-8")
    assert "# W17 安装后 smoke e2e" in text
    assert "| init |" in text
    assert "| turn |" in text
    assert "| task |" in text
    assert "| replay |" in text
    assert "通过" in text


def test_release_docs_link_the_one_command_install_and_notes() -> None:
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    release = (REPO / "docs" / "RELEASE.md").read_text(encoding="utf-8")
    changelog = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")

    assert "./install.sh" in readme
    assert f"release-notes/v{EXPECTED_VERSION}.md" in readme
    assert "./install.sh" in release
    assert "smoke_e2e.py" in release
    assert f"release-notes/v{EXPECTED_VERSION}.md" in changelog
