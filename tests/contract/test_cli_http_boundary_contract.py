"""P64 并行线：CLI / HTTP 错误码与退出码边界契约。

这份契约回答两个问题，并把答案冻结成可审阅的边界快照：

1. CLI 的退出码边界只有 ``0 / 1 / 2 / 3 / 130`` 五个值；每个错误码解析到哪一个，
   必须与 ``platoon errors --json`` 和用户指南 6.6 一致。
2. HTTP 渠道的每个错误仍然是 JSON envelope，``error`` 是目录里的稳定错误码，
   ``status`` 与 HTTP 状态行一致；405 必须带 ``Allow``，401 必须带
   ``WWW-Authenticate``，未知路由不能被误报成 405。

``cli_http_boundary_snapshot.json`` 是错误码 → 退出码 / HTTP 状态的 golden 矩阵，
同时记录每个路由允许的方法。测试会逐项对比运行时目录；新增或修改错误码时，
先审阅差异，再显式更新：

    UPDATE_CLI_HTTP_BOUNDARY=1 .venv/bin/python -m pytest \
        tests/contract/test_cli_http_boundary_contract.py -k snapshot
"""

from __future__ import annotations

import http.client
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

import platoon
import platoon.cli as cli
from platoon.errors import (
    CLI_ERROR_CODES,
    CONTRACT_ERROR_CODES,
    ERROR_CATALOG,
    ERROR_SPECS,
    EXIT_CONTRACT_ERROR,
    EXIT_INTERRUPTED,
    EXIT_LOCAL_ERROR,
    EXIT_OK,
    EXIT_TIMEOUT,
    exit_code_for,
    http_status_for,
)
from tests.contract.conftest import INVITATION_TOKEN
from tests.contract.schema_support import TOKEN

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"
SNAPSHOT_PATH = Path(__file__).with_name("cli_http_boundary_snapshot.json")

# 普通错误码只能落到目录声明的状态；413 是请求体上限的独立边界，不映射到某个
# 业务错误码（oversize 仍是 invalid_request）。
BOUNDARY_STATUSES = frozenset({413})
METHOD_PROBES = ("HEAD", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE")


ROUTE_CASES: tuple[tuple[str, str, list[str]], ...] = (
    ("/health", "/health", ["GET"]),
    ("/usage", "/usage", ["GET"]),
    ("/budget", "/budget", ["GET"]),
    ("/members", "/members", ["GET"]),
    ("/approvals", "/approvals", ["GET"]),
    ("/tasks", "/tasks", ["POST"]),
    ("/webhook", "/webhook", ["POST"]),
    ("/tasks/{task_id}", "/tasks/t-running", ["GET"]),
    ("/approvals/{task_id}/takeover", "/approvals/t-approval/takeover", ["POST"]),
    ("/invitations/{token}", f"/invitations/{INVITATION_TOKEN}", ["GET"]),
    ("/invitations/{token}/accept", f"/invitations/{INVITATION_TOKEN}/accept", ["POST"]),
)


def _canonical(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _runtime_snapshot() -> dict[str, Any]:
    return {
        "snapshot_version": 1,
        "exit_codes": {
            "ok": EXIT_OK,
            "local_error": EXIT_LOCAL_ERROR,
            "contract_error": EXIT_CONTRACT_ERROR,
            "timeout": EXIT_TIMEOUT,
            "interrupted": EXIT_INTERRUPTED,
        },
        "status_classes": {
            "client_error": [400, 401, 403, 404, 405, 409, 410, 413, 429],
            "server_error": [500],
        },
        "routes": {template: allow for template, _path, allow in ROUTE_CASES},
        "errors": [
            {
                "code": spec.code,
                "category": spec.category,
                "scope": spec.scope,
                "exit_code": spec.exit_code,
                "http_status": spec.http_status,
            }
            for spec in ERROR_CATALOG
        ],
    }


def _snapshot() -> dict[str, Any]:
    return json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))


def _request(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    token: str | None = TOKEN,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    all_headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token is not None:
        all_headers["Authorization"] = f"Bearer {token}"
    all_headers.update(headers or {})
    request = Request(url, data=data, method=method, headers=all_headers)
    try:
        with urlopen(request, timeout=10) as response:
            return int(response.status), dict(response.headers), response.read()
    except HTTPError as exc:
        return int(exc.code), dict(exc.headers), exc.read()


def _json_body(status: int, body: bytes) -> dict[str, Any]:
    assert body, f"HTTP {status} 的响应体为空"
    return json.loads(body)


def _run_cli(args: list[str], *, cwd: Path, timeout: int = 60) -> subprocess.CompletedProcess[str]:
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


def _first_error_code(result: subprocess.CompletedProcess[str]) -> str:
    assert "Traceback" not in result.stderr, result.stderr
    lines = result.stderr.splitlines()
    assert lines, "错误必须写到 stderr"
    match = re.match(r"^([a-z][a-z_]*): .+", lines[0])
    assert match is not None, result.stderr
    assert any(line.startswith("提示：") for line in lines[1:]), result.stderr
    return match.group(1)


def test_boundary_snapshot_is_canonical_and_matches_runtime() -> None:
    raw = SNAPSHOT_PATH.read_text(encoding="utf-8")
    data = json.loads(raw)
    assert raw == _canonical(data), "边界快照必须是 canonical JSON（2 空格缩进 + 末尾换行）"

    runtime = _runtime_snapshot()
    if os.getenv("UPDATE_CLI_HTTP_BOUNDARY") == "1":
        SNAPSHOT_PATH.write_text(_canonical(runtime), encoding="utf-8")
        return
    assert data == runtime, "错误码 / 退出码 / HTTP 状态边界发生漂移；审阅后显式更新快照"


@pytest.mark.feature("F-CLI-010")
def test_exit_code_domain_is_closed_and_catalog_derived() -> None:
    snapshot = _snapshot()
    assert set(snapshot["exit_codes"].values()) == {0, 1, 2, 3, 130}
    assert snapshot["exit_codes"] == {
        "ok": cli.EXIT_OK,
        "local_error": cli.EXIT_LOCAL_ERROR,
        "contract_error": cli.EXIT_CONTRACT_ERROR,
        "timeout": cli.EXIT_TIMEOUT,
        "interrupted": cli.EXIT_INTERRUPTED,
    }

    contract = {spec.code for spec in ERROR_CATALOG if spec.scope == "contract"}
    cli_codes = {spec.code for spec in ERROR_CATALOG if spec.scope == "cli"}
    assert contract == CONTRACT_ERROR_CODES
    assert cli_codes == CLI_ERROR_CODES
    assert not (contract & cli_codes)

    all_exit_codes = {EXIT_LOCAL_ERROR, EXIT_CONTRACT_ERROR, EXIT_TIMEOUT, EXIT_INTERRUPTED}
    for spec in ERROR_CATALOG:
        assert spec.exit_code in all_exit_codes, spec.code
        if spec.scope == "contract":
            assert spec.exit_code in {EXIT_LOCAL_ERROR, EXIT_CONTRACT_ERROR}, spec.code
        else:
            assert spec.exit_code in {EXIT_LOCAL_ERROR, EXIT_TIMEOUT, EXIT_INTERRUPTED}, spec.code

    # 0 是成功，不是错误码；未知错误码按契约错误处理，不能落到 1/3/130。
    assert all(spec.exit_code != EXIT_OK for spec in ERROR_CATALOG)
    assert exit_code_for("not_a_real_code") == EXIT_CONTRACT_ERROR
    assert exit_code_for("file_not_found") == EXIT_LOCAL_ERROR
    assert exit_code_for("timeout") == EXIT_TIMEOUT
    assert exit_code_for("interrupted") == EXIT_INTERRUPTED


@pytest.mark.feature("F-CLI-010")
def test_http_status_domain_is_closed_and_413_is_the_only_boundary_status() -> None:
    snapshot = _snapshot()
    client_error = set(snapshot["status_classes"]["client_error"])
    server_error = set(snapshot["status_classes"]["server_error"])
    declared = client_error | server_error
    mapped = {spec.http_status for spec in ERROR_CATALOG if spec.http_status is not None}
    assert mapped <= declared
    assert 413 in declared
    assert {413} == BOUNDARY_STATUSES
    assert not (BOUNDARY_STATUSES & mapped), "413 只用于请求体上限，不绑定到普通错误码"
    assert all(400 <= status <= 599 for status in declared)

    for spec in ERROR_CATALOG:
        assert http_status_for(spec.code) == spec.http_status, spec.code
        if spec.http_status is None:
            assert spec.scope in {"contract", "cli"}
        else:
            assert 400 <= spec.http_status <= 599, spec.code


@pytest.mark.feature("F-CLI-009")
def test_cli_success_boundaries_exit_zero_with_clean_stderr(tmp_path: Path) -> None:
    cases = ([], ["--help"], ["--version"])
    for args in cases:
        result = _run_cli(args, cwd=tmp_path)
        assert result.returncode == EXIT_OK, (args, result.stderr)
        assert result.stderr == "", (args, result.stderr)
        assert "Traceback" not in result.stderr
    assert "usage: platoon" in _run_cli([], cwd=tmp_path).stdout
    version = _run_cli(["--version"], cwd=tmp_path).stdout
    assert re.fullmatch(rf"platoon {re.escape(platoon.__version__)}\n", version), version


@pytest.mark.feature("F-CLI-009")
def test_cli_usage_errors_stay_at_exit_two(tmp_path: Path) -> None:
    cases = (
        ["no-such-command"],
        ["validate"],
        ["run"],
        ["invitations", "missing.yaml", "--status", "weird"],
    )
    for args in cases:
        result = _run_cli(args, cwd=tmp_path)
        assert result.returncode == EXIT_CONTRACT_ERROR, (args, result.stderr)
        assert result.stdout == "", (args, result.stdout)
        assert "参数错误" in result.stderr, args
        assert "提示：" in result.stderr, args
        assert "Traceback" not in result.stderr, args


@pytest.mark.feature("F-CLI-009")
def test_cli_runtime_errors_follow_the_catalog_exit_codes(tmp_path: Path) -> None:
    spec = tmp_path / "org.yaml"
    spec.write_text(
        """\
org: boundary-demo
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
""",
        encoding="utf-8",
    )
    script = tmp_path / "wait.yaml"
    script.write_text("pm:\n  - {action: wait}\n", encoding="utf-8")
    record_dir = tmp_path / "recordings"

    cases: tuple[tuple[list[str], str, int, bool], ...] = (
        (["validate", str(tmp_path / "missing.yaml")], "invalid_org_spec", EXIT_CONTRACT_ERROR, False),
        (["replay", str(tmp_path / "missing.json")], "cli_error", EXIT_LOCAL_ERROR, False),
        (
            [
                "run",
                str(spec),
                "--script",
                str(script),
                "--record-dir",
                str(record_dir),
                "--submit",
                "不会完成的目标",
                "--to",
                "pm",
                "--wait",
                "0.1",
                "--wait-state",
                "succeeded",
                "--json",
            ],
            "timeout",
            EXIT_TIMEOUT,
            True,
        ),
    )

    for args, code, exit_code, has_stdout in cases:
        result = _run_cli(args, cwd=tmp_path)
        assert result.returncode == exit_code, (args, result.stderr)
        assert result.returncode == exit_code_for(code), (args, result.stderr)
        assert _first_error_code(result) == code, (args, result.stderr)
        assert code in ERROR_SPECS, code
        assert (result.stdout != "") is has_stdout, (args, result.stdout, result.stderr)


@pytest.mark.feature("F-COMM-004")
@pytest.mark.parametrize(("template", "path", "allow"), ROUTE_CASES, ids=[case[0] for case in ROUTE_CASES])
def test_unsupported_methods_are_stable_json_405(
    server: Any, template: str, path: str, allow: list[str]
) -> None:
    for method in METHOD_PROBES:
        if method in allow:
            continue
        status, headers, body = _request(server.url + path, method=method)
        assert status == 405, (method, template, status, body[:200])
        assert headers.get("Allow") == ", ".join(allow), (method, headers)
        assert headers.get("Cache-Control") == "no-store", (method, headers)
        assert headers.get("Content-Type", "").lower().startswith("application/json"), (method, headers)
        if method == "HEAD":
            assert body == b"", (template, body[:200])
            continue
        payload = _json_body(status, body)
        assert payload["error"] == "method_not_allowed", (method, payload)
        assert payload["status"] == 405, (method, payload)
        assert payload.get("hint"), (method, payload)


@pytest.mark.feature("F-COMM-004")
def test_unknown_route_wins_over_method_not_allowed(server: Any) -> None:
    for method in ("GET", "POST", "PUT", "HEAD", "TRACE"):
        status, headers, body = _request(server.url + "/no-such-route", method=method)
        assert status == 404, (method, status, body[:200])
        assert "Allow" not in headers, (method, headers)
        if method == "HEAD":
            assert body == b""
            continue
        payload = _json_body(status, body)
        assert payload["error"] == "not_found", (method, payload)
        assert payload["status"] == 404, (method, payload)


@pytest.mark.feature("F-COMM-004")
def test_authentication_boundaries_are_locked(server: Any) -> None:
    status, headers, body = _request(server.url + "/usage", token=None)
    assert status == 401
    assert headers.get("WWW-Authenticate") == "Bearer"
    assert _json_body(status, body)["error"] == "unauthorized"

    status, _, body = _request(server.url + "/usage", token="wrong-token")
    assert status == 401
    assert _json_body(status, body)["error"] == "unauthorized"

    for headers in (
        {"X-Platoon-Token": TOKEN},
        {"Authorization": f"bearer {TOKEN}"},
    ):
        status, _, body = _request(server.url + "/usage", token=None, headers=headers)
        assert status == 200, (headers, status, body[:200])

    status, _, body = _request(server.url + "/usage", headers={"Authorization": f"Basic {TOKEN}"})
    assert status == 401
    assert _json_body(status, body)["error"] == "unauthorized"

    # /health 是公开探针；带错令牌也不应变成 401。
    status, _, body = _request(server.url + "/health", token="wrong-token")
    assert status == 200
    assert _json_body(status, body)["ok"] is True


@pytest.mark.feature("F-COMM-004")
def test_query_integer_and_agent_boundaries(server: Any) -> None:
    for query in ("limit=1", "offset=0", "offset=999"):
        status, _, body = _request(server.url + "/members?" + query)
        assert status == 200, (query, body[:200])

    for query, field in (
        ("limit=0", "limit"),
        ("limit=-1", "limit"),
        ("limit=abc", "limit"),
        ("offset=-1", "offset"),
        ("offset=abc", "offset"),
    ):
        status, _, body = _request(server.url + "/members?" + query)
        assert status == 400, (query, status)
        payload = _json_body(status, body)
        assert payload["error"] == "invalid_request", (query, payload)
        assert payload["status"] == 400
        assert field in payload["reason"], (query, payload)

    status, _, body = _request(server.url + "/usage?agent=")
    assert status == 200
    assert "agent" not in _json_body(status, body), "空 agent 应按组织级用量处理"

    status, _, body = _request(server.url + "/usage?agent=pm&agent=dev")
    assert status == 200
    assert _json_body(status, body)["agent"] == "pm", "重复 agent 只取第一个值"

    status, _, body = _request(server.url + "/usage?agent=ghost")
    assert status == 400
    assert _json_body(status, body)["error"] == "unknown_agent"


def _oversized_request(server: Any, path: str) -> tuple[int, dict[str, str], bytes]:
    """声明超过 1 MiB 的 Content-Length，但不真正发送请求体。"""
    connection = http.client.HTTPConnection(server.host, server.port, timeout=10)
    try:
        connection.putrequest("POST", path)
        connection.putheader("Authorization", f"Bearer {TOKEN}")
        connection.putheader("Content-Type", "application/json")
        connection.putheader("Content-Length", str((1 << 20) + 1))
        connection.endheaders()
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


@pytest.mark.feature("F-COMM-004")
def test_oversized_body_is_413_on_json_post_routes(server: Any) -> None:
    paths = ("/tasks", f"/invitations/{INVITATION_TOKEN}/accept")
    for path in paths:
        status, headers, body = _oversized_request(server, path)
        assert status == 413, (path, status, body[:200])
        assert headers.get("Cache-Control") == "no-store", (path, headers)
        payload = _json_body(status, body)
        assert payload["error"] == "invalid_request", (path, payload)
        assert payload["status"] == 413, (path, payload)
        assert "1 MiB" in payload["reason"], (path, payload)
        assert "Traceback" not in json.dumps(payload, ensure_ascii=False)
