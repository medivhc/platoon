"""P43：P36 健壮性回归（issue #49 / #50 / #51）。

P36 已修掉三类问题的主路径；本模块锁定后续暴露的边界：

- #49：``create_server`` 抛出非 ``OSError`` 异常时也要停止已启动的组织、不打印 traceback。
- #50：数值参数的有限性/范围之外，极端但有限的 ``--ttl`` 与非法 ``--since`` 也不能落到
  traceback 或 HTTP 渠道的 ``invalid_request`` 文案。
- #51：目录/上级路径错误的提示要指向当前命令真正需要的文件类型，而不是只有 ``--script``。
"""

from __future__ import annotations

import argparse
import json
import os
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
org: p43
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
"""


def _run(args: list[str], *, cwd: Path, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")
    return subprocess.run(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd,
        env=env,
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


# ---- issue #49：serve 端口/网络失败 -------------------------------------


def test_issue_49_unexpected_server_failure_stops_org_without_traceback(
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
        # 解析器/平台层可能抛出 OSError 之外的异常，同样不能泄漏已启动的 Org。
        raise RuntimeError("resolver crashed")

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
    assert "--port 0" in captured.err
    assert "Traceback" not in captured.err


def test_issue_49_port_boundaries_are_validated_by_the_parser() -> None:
    assert cli._port_number("0") == 0
    assert cli._port_number("65535") == 65535
    for raw in ("-1", "65536", "70000"):
        with pytest.raises(argparse.ArgumentTypeError):
            cli._port_number(raw)


# ---- issue #50：--wait / --ttl / --limit / --since ----------------------


@pytest.mark.parametrize(
    ("command", "args", "needle"),
    [
        ("run", ["run", "{spec}", "--submit", "目标", "--to", "pm", "--wait=-inf"], "有限数字"),
        ("run", ["run", "{spec}", "--submit", "目标", "--to", "pm", "--wait=Infinity"], "有限数字"),
        ("run", ["run", "{spec}", "--submit", "目标", "--to", "pm", "--wait=1e309"], "有限数字"),
        ("invite", ["invite", "{spec}", "dave", "--ttl", "1e18"], "有效期过长"),
        ("invite", ["invite", "{spec}", "dave", "--ttl", "1e308"], "有效期过长"),
        ("audit", ["audit", "{spec}", "--limit", "1e309"], "必须是整数"),
        ("audit", ["audit", "{spec}", "--since", "nonsense"], "ISO 8601"),
    ],
)
def test_issue_50_extreme_values_fail_at_argparse(
    tmp_path: Path, command: str, args: list[str], needle: str
) -> None:
    spec = _spec(tmp_path)
    resolved = [str(spec) if arg == "{spec}" else arg for arg in args]

    result = _run(resolved, cwd=tmp_path)

    assert result.returncode == cli.EXIT_CONTRACT_ERROR
    assert "参数错误" in result.stderr
    assert needle in result.stderr
    assert f"platoon {command} --help" in result.stderr
    assert "invalid_request" not in result.stderr
    _assert_no_traceback(result)


def test_issue_50_since_accepts_iso_time(tmp_path: Path) -> None:
    result = _run(
        [
            "audit",
            str(_spec(tmp_path)),
            "--record-dir",
            str(tmp_path / "rec"),
            "--since",
            "2026-01-01T00:00:00Z",
            "--json",
        ],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_OK, result.stderr
    assert json.loads(result.stdout) == []
    _assert_no_traceback(result)


def test_issue_50_ttl_accepts_a_reasonable_boundary(tmp_path: Path) -> None:
    result = _run(
        [
            "invite",
            str(_spec(tmp_path)),
            "dave",
            "--ttl",
            "3600",
            "--record-dir",
            str(tmp_path / "rec"),
        ],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_OK, result.stderr
    assert "dave" in result.stdout
    _assert_no_traceback(result)


# ---- issue #51：脚本 / 录制 / 目录错误提示 ------------------------------


def test_issue_51_replay_directory_hint_mentions_a_recording(tmp_path: Path) -> None:
    result = _run(["replay", str(tmp_path)], cwd=tmp_path)

    assert result.returncode == cli.EXIT_LOCAL_ERROR
    assert "路径指向目录" in result.stderr
    assert "回放需要录制文件" in result.stderr
    assert "replay recordings/run.json" in result.stderr
    _assert_no_traceback(result)


def test_issue_51_compare_directory_hint_mentions_a_recording(tmp_path: Path) -> None:
    result = _run(["compare", str(tmp_path)], cwd=tmp_path)

    assert result.returncode == cli.EXIT_LOCAL_ERROR
    assert "路径指向目录" in result.stderr
    assert "对比需要录制文件" in result.stderr
    assert "compare recordings/run.json" in result.stderr
    _assert_no_traceback(result)


def test_issue_51_export_directory_hint_names_export(tmp_path: Path) -> None:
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
            "--export",
            str(tmp_path),
        ],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_LOCAL_ERROR
    assert "路径指向目录" in result.stderr
    assert "--export" in result.stderr
    _assert_no_traceback(result)


def test_issue_51_record_dir_with_file_parent_has_a_specific_hint(tmp_path: Path) -> None:
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("plain file", encoding="utf-8")

    result = _run(
        ["run", str(_spec(tmp_path)), "--record-dir", str(blocker / "rec")],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_LOCAL_ERROR
    assert "Not a directory" in result.stderr
    assert "`--record-dir`" in result.stderr
    _assert_no_traceback(result)
