"""P36 CLI 错误旅程：缺参数、非法数值、文件/脚本与网络失败。

P34 补齐了错误码到提示的映射，但没有覆盖“用户真的按错误路径操作”的体验。
本模块从产品视角走一遍常见失败路径，锁定退出码、提示可操作性、无 traceback，
以及 `serve` 启动失败后的资源清理。
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import platoon.api as api
import platoon.cli as cli
import platoon.httpapi as httpapi

pytestmark = pytest.mark.feature("F-CLI-009")

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"

SPEC = """\
org: journey
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
"""


def _run(
    args: list[str], *, cwd: Path, input_text: str | None = None, timeout: int = 60
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")
    return subprocess.run(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd,
        env=env,
        input=input_text,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def _spec(tmp_path: Path) -> Path:
    path = tmp_path / "org.yaml"
    path.write_text(SPEC, encoding="utf-8")
    return path


def _assert_no_traceback(result: subprocess.CompletedProcess[str]) -> None:
    assert "Traceback" not in result.stderr, result.stderr


@pytest.mark.parametrize("args", [["run"], ["validate"], ["replay"], ["compare"], ["serve"]])
def test_missing_arguments_are_parameter_errors(tmp_path: Path, args: list[str]) -> None:
    result = _run(args, cwd=tmp_path)

    assert result.returncode == cli.EXIT_CONTRACT_ERROR
    assert "参数错误" in result.stderr
    assert "提示：运行 `platoon" in result.stderr
    _assert_no_traceback(result)


@pytest.mark.parametrize("port", ["-1", "65536", "70000"])
def test_serve_rejects_out_of_range_ports(tmp_path: Path, port: str) -> None:
    result = _run(["serve", str(_spec(tmp_path)), "--port", port], cwd=tmp_path)

    assert result.returncode == cli.EXIT_CONTRACT_ERROR
    assert "端口必须在 0-65535 之间" in result.stderr
    assert "platoon serve --help" in result.stderr
    _assert_no_traceback(result)


@pytest.mark.parametrize("wait", ["inf", "nan", "-1"])
def test_wait_rejects_non_finite_or_negative_values(tmp_path: Path, wait: str) -> None:
    result = _run(
        [
            "run",
            str(_spec(tmp_path)),
            "--record-dir",
            str(tmp_path / "rec"),
            "--submit",
            "目标",
            "--to",
            "pm",
            "--wait",
            wait,
        ],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_CONTRACT_ERROR
    assert "--wait" in result.stderr
    assert "有限" in result.stderr or "非负" in result.stderr
    _assert_no_traceback(result)


def test_wait_zero_is_a_valid_boundary(tmp_path: Path) -> None:
    result = _run(
        [
            "run",
            str(_spec(tmp_path)),
            "--record-dir",
            str(tmp_path / "rec"),
            "--submit",
            "目标",
            "--to",
            "pm",
            "--wait",
            "0",
        ],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_OK, result.stderr
    assert "state: running" in result.stdout


@pytest.mark.parametrize("ttl", ["-1", "0", "nan", "inf"])
def test_invite_ttl_rejects_non_positive_or_non_finite(tmp_path: Path, ttl: str) -> None:
    result = _run(
        ["invite", str(_spec(tmp_path)), "dave", "--ttl", ttl, "--record-dir", str(tmp_path / "rec")],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_CONTRACT_ERROR
    assert "--ttl" in result.stderr
    assert "platoon invite --help" in result.stderr
    assert "invalid_request" not in result.stderr
    _assert_no_traceback(result)


@pytest.mark.parametrize("limit", ["-1", "0"])
def test_audit_limit_rejects_non_positive_values(tmp_path: Path, limit: str) -> None:
    result = _run(
        ["audit", str(_spec(tmp_path)), "--limit", limit, "--record-dir", str(tmp_path / "rec")],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_CONTRACT_ERROR
    assert "--limit" in result.stderr
    assert "platoon audit --help" in result.stderr
    assert "invalid_request" not in result.stderr
    _assert_no_traceback(result)


def test_serve_reports_port_in_use_with_actionable_hint(tmp_path: Path) -> None:
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    try:
        port = blocker.getsockname()[1]
        result = _run(
            [
                "serve",
                str(_spec(tmp_path)),
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--record-dir",
                str(tmp_path / "rec"),
            ],
            cwd=tmp_path,
            timeout=30,
        )
    finally:
        blocker.close()

    assert result.returncode == cli.EXIT_LOCAL_ERROR
    assert "Address already in use" in result.stderr
    assert "端口已被占用" in result.stderr
    assert "--port 0" in result.stderr
    _assert_no_traceback(result)


def test_serve_reports_unresolvable_host_with_actionable_hint(tmp_path: Path) -> None:
    result = _run(
        [
            "serve",
            str(_spec(tmp_path)),
            "--host",
            "256.256.256.256",
            "--record-dir",
            str(tmp_path / "rec"),
        ],
        cwd=tmp_path,
        timeout=30,
    )

    assert result.returncode == cli.EXIT_LOCAL_ERROR
    assert "Name or service not known" in result.stderr
    assert "`--host`" in result.stderr
    _assert_no_traceback(result)


def test_serve_startup_failure_stops_the_org(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class _FakeOrg:
        spec = type("Spec", (), {"name": "fake"})()

        def __init__(self) -> None:
            self.stopped = False

        def stop(self) -> None:
            self.stopped = True

    org = _FakeOrg()
    monkeypatch.setattr(api, "launch", lambda *args, **kwargs: org)

    def _fail(*args: Any, **kwargs: Any) -> Any:
        raise OSError(98, "Address already in use")

    monkeypatch.setattr(httpapi, "create_server", _fail)

    code = cli.main(
        [
            "serve",
            str(_spec(tmp_path)),
            "--record-dir",
            str(tmp_path / "rec"),
        ]
    )

    captured = capsys.readouterr()
    assert code == cli.EXIT_LOCAL_ERROR
    assert org.stopped is True
    assert "无法启动 HTTP 服务" in captured.err
    assert "端口已被占用" in captured.err


def test_script_yaml_error_is_compact_and_actionable(tmp_path: Path) -> None:
    script = tmp_path / "bad.yaml"
    script.write_text("not: [a, map\n", encoding="utf-8")

    result = _run(
        [
            "run",
            str(_spec(tmp_path)),
            "--record-dir",
            str(tmp_path / "rec"),
            "--script",
            str(script),
        ],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_LOCAL_ERROR
    assert "脚本 YAML 解析失败（第" in result.stderr
    assert "检查 YAML 缩进" in result.stderr
    assert "while parsing" not in result.stderr
    _assert_no_traceback(result)


def test_missing_script_hint_points_at_the_script_path(tmp_path: Path) -> None:
    result = _run(
        [
            "run",
            str(_spec(tmp_path)),
            "--record-dir",
            str(tmp_path / "rec"),
            "--script",
            str(tmp_path / "missing.yaml"),
        ],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_LOCAL_ERROR
    assert "无法读取脚本文件" in result.stderr
    assert "`--script`" in result.stderr
    _assert_no_traceback(result)


def test_record_dir_pointing_at_a_file_has_a_specific_hint(tmp_path: Path) -> None:
    record_dir = tmp_path / "recordings"
    record_dir.write_text("not a directory", encoding="utf-8")

    result = _run(
        ["run", str(_spec(tmp_path)), "--record-dir", str(record_dir)],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_LOCAL_ERROR
    assert "File exists" in result.stderr
    assert "`--record-dir`" in result.stderr
    _assert_no_traceback(result)


def test_replay_directory_has_a_specific_hint(tmp_path: Path) -> None:
    result = _run(["replay", str(tmp_path)], cwd=tmp_path)

    assert result.returncode == cli.EXIT_LOCAL_ERROR
    assert "Is a directory" in result.stderr
    assert "路径指向目录" in result.stderr
    _assert_no_traceback(result)


def test_script_directory_has_a_directory_specific_hint(tmp_path: Path) -> None:
    """``--script`` 指向目录时不能被泛化成“路径是否可读”，要直接提示换文件路径。"""
    result = _run(
        [
            "run",
            str(_spec(tmp_path)),
            "--record-dir",
            str(tmp_path / "rec"),
            "--script",
            str(tmp_path),
        ],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_LOCAL_ERROR
    assert "Is a directory" in result.stderr
    assert "路径指向目录" in result.stderr
    assert "--script" in result.stderr
    _assert_no_traceback(result)


def test_empty_script_file_reports_the_mapping_shape(tmp_path: Path) -> None:
    script = tmp_path / "empty.yaml"
    script.write_text("", encoding="utf-8")

    result = _run(
        [
            "run",
            str(_spec(tmp_path)),
            "--record-dir",
            str(tmp_path / "rec"),
            "--script",
            str(script),
        ],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_LOCAL_ERROR
    assert "脚本文件必须是角色到回合列表的映射" in result.stderr
    assert "脚本格式是" in result.stderr
    _assert_no_traceback(result)


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["serve", "{spec}", "--port", "abc"], "端口必须是整数"),
        (["invite", "{spec}", "dave", "--ttl", "abc", "--record-dir", "{rec}"], "必须是数字"),
        (["audit", "{spec}", "--limit", "1.5", "--record-dir", "{rec}"], "必须是整数"),
        (
            [
                "run",
                "{spec}",
                "--record-dir",
                "{rec}",
                "--submit",
                "目标",
                "--to",
                "pm",
                "--wait",
                "soon",
            ],
            "必须是数字",
        ),
    ],
)
def test_numeric_options_reject_non_numeric_text(tmp_path: Path, args: list[str], expected: str) -> None:
    spec = _spec(tmp_path)
    record_dir = tmp_path / "rec"
    resolved = [str(spec) if arg == "{spec}" else str(record_dir) if arg == "{rec}" else arg for arg in args]

    result = _run(resolved, cwd=tmp_path)

    assert result.returncode == cli.EXIT_CONTRACT_ERROR
    assert "参数错误" in result.stderr
    assert expected in result.stderr
    _assert_no_traceback(result)


def test_audit_limit_one_is_a_valid_boundary(tmp_path: Path) -> None:
    result = _run(
        [
            "audit",
            str(_spec(tmp_path)),
            "--limit",
            "1",
            "--record-dir",
            str(tmp_path / "rec"),
            "--json",
        ],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_OK, result.stderr
    assert json.loads(result.stdout) == []
    _assert_no_traceback(result)
