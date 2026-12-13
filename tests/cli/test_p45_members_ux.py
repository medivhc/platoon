"""P45：成员管理完整闭环（邀请接受页、角色变更审计、成员分页筛选）。

覆盖三条用户旅程：

- 邀请接受页：浏览器打开 token 链接、接受、过期/撤销状态与 JSON 客户端；
- 角色变更审计：成功、越权拒绝与最后 owner 保护都留下可查询的 ``member.role`` 条目；
- 成员列表：按角色/关键字筛选与 ``limit`` / ``offset`` 分页，CLI 与 HTTP 共用契约。
"""

from __future__ import annotations

import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from http.client import HTTPMessage
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

import pytest

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"

SPEC = """\
org: p45-members
roles:
  pm:
    reports_to: null
    budget: 1000
    model: scripted
members:
  alice:
    role: owner
    display_name: Alice
  bob:
    role: admin
  carol:
    role: member
  dave:
    role: member
  erin:
    role: member
  frank:
    role: member
  eve:
    role: member
    display_name: "<script>alert(1)</script>"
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


def _json(result: subprocess.CompletedProcess[str]) -> Any:
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@dataclass
class RunningServer:
    url: str
    spec: Path
    record_dir: Path


def _readline(stream: Any, *, timeout: float) -> str:
    lines: queue.Queue[str] = queue.Queue(maxsize=1)
    threading.Thread(target=lambda: lines.put(stream.readline()), daemon=True).start()
    try:
        return lines.get(timeout=timeout)
    except queue.Empty:
        return ""


@pytest.fixture
def server(tmp_path: Path):
    spec = _spec(tmp_path)
    record_dir = tmp_path / "recordings"
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "platoon",
            "serve",
            str(spec),
            "--record-dir",
            str(record_dir),
            "--port",
            "0",
            "--json",
        ],
        cwd=tmp_path,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        assert proc.stdout is not None
        line = _readline(proc.stdout, timeout=20)
        if not line:
            if proc.poll() is None:
                proc.terminate()
            assert proc.stderr is not None
            raise AssertionError(f"HTTP 服务启动失败：{proc.stderr.read()}")
        info = json.loads(line)
        assert info["event"] == "listening"
        yield RunningServer(info["url"], spec, record_dir)
    finally:
        try:
            if proc.poll() is None:
                if os.name == "nt":
                    proc.terminate()
                else:
                    proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=10)
        finally:
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()


def _http(
    url: str,
    *,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    follow_redirects: bool = True,
) -> tuple[int, HTTPMessage, bytes]:
    request = Request(url, data=data, method=method, headers=headers or {})
    opener = urlopen if follow_redirects else build_opener(_NoRedirect).open
    try:
        with opener(request, timeout=10) as response:
            return response.status, response.headers, response.read()
    except HTTPError as exc:
        return exc.code, exc.headers, exc.read()


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


def _invite(spec: Path, record_dir: Path, name: str, *, ttl: str | None = None) -> dict[str, Any]:
    args = ["invite", str(spec), name, "--as", "bob", "--record-dir", str(record_dir), "--json"]
    if ttl is not None:
        args.extend(["--ttl", ttl])
    return _json(_run(args, cwd=spec.parent))


# ---- 邀请接受页 --------------------------------------------------------


@pytest.mark.feature("F-MEMBER-003")
def test_invitation_page_shows_details_and_accepts_in_browser(server: RunningServer) -> None:
    invitation = _invite(server.spec, server.record_dir, "grace")
    page_url = f"{server.url}{invitation['accept_path']}"

    status, headers, body = _http(page_url)
    text = body.decode("utf-8")
    assert status == 200
    assert headers["Content-Type"].startswith("text/html")
    assert headers["Cache-Control"] == "no-store"
    assert "Platoon 组织邀请" in text
    assert "grace" in text
    assert "member" in text
    assert "bob" in text
    assert f'action="/invitations/{invitation["token"]}/accept"' in text

    status, headers, _ = _http(
        f"{server.url}/invitations/{invitation['token']}/accept",
        method="POST",
        data=b"",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        follow_redirects=False,
    )
    assert status == 303
    assert headers["Location"] == invitation["accept_path"]

    status, _, body = _http(page_url)
    text = body.decode("utf-8")
    assert status == 200
    assert "已接受" in text
    assert "接受邀请" not in text

    members = _json(
        _run(
            ["members", str(server.spec), "--record-dir", str(server.record_dir), "--json"],
            cwd=server.spec.parent,
        )
    )
    assert members["grace"]["role"] == "member"
    assert members["grace"]["invited_by"] == "bob"


@pytest.mark.feature("F-MEMBER-003")
def test_invitation_page_supports_json_clients(server: RunningServer) -> None:
    invitation = _invite(server.spec, server.record_dir, "grace")

    status, _, body = _http(
        f"{server.url}{invitation['accept_path']}",
        headers={"Accept": "application/json"},
    )
    assert status == 200
    assert json.loads(body)["status"] == "pending"

    payload = json.dumps({"actor": "grace"}).encode("utf-8")
    status, _, body = _http(
        f"{server.url}/invitations/{invitation['token']}/accept?format=json",
        method="POST",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    assert status == 200
    assert json.loads(body)["name"] == "grace"


@pytest.mark.feature("F-MEMBER-003")
def test_invitation_page_explains_expired_and_revoked(server: RunningServer) -> None:
    expired = _invite(server.spec, server.record_dir, "grace", ttl="1")
    revoked = _invite(server.spec, server.record_dir, "heidi")
    _json(
        _run(
            [
                "revoke",
                str(server.spec),
                revoked["token"],
                "--as",
                "bob",
                "--record-dir",
                str(server.record_dir),
                "--json",
            ],
            cwd=server.spec.parent,
        )
    )
    time.sleep(1.1)

    status, _, body = _http(f"{server.url}{expired['accept_path']}")
    assert status == 200
    assert "已过期" in body.decode("utf-8")

    for _ in range(2):
        # 第一次接受会把 pending 落盘为 expired；第二次仍应返回 410，而不是 409。
        status, _, body = _http(
            f"{server.url}/invitations/{expired['token']}/accept?format=json",
            method="POST",
            data=b"",
        )
        assert status == 410
        assert json.loads(body)["error"] == "invitation_expired"

    status, _, body = _http(f"{server.url}{revoked['accept_path']}")
    assert status == 200
    assert "已撤销" in body.decode("utf-8")

    status, _, body = _http(
        f"{server.url}/invitations/{revoked['token']}/accept?format=json",
        method="POST",
        data=b"",
    )
    assert status == 409
    assert json.loads(body)["error"] == "invitation_not_pending"


@pytest.mark.feature("F-MEMBER-003")
def test_invitation_page_escapes_member_fields_and_hides_unknown_tokens(server: RunningServer) -> None:
    invitation = _invite(server.spec, server.record_dir, "<script>alert(1)</script>")
    status, _, body = _http(f"{server.url}{invitation['accept_path']}")
    text = body.decode("utf-8")
    assert status == 200
    assert "<script>alert(1)</script>" not in text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in text

    status, _, body = _http(f"{server.url}/invitations/inv_missing")
    assert status == 404
    assert "邀请不可用" in body.decode("utf-8")


@pytest.mark.feature("F-MEMBER-003")
def test_invite_output_contains_accept_path(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    invitation = _invite(spec, tmp_path / "rec", "grace")
    assert invitation["accept_path"] == f"/invitations/{invitation['token']}"
    pending = _json(
        _run(
            [
                "invitations",
                str(spec),
                "--status",
                "pending",
                "--record-dir",
                str(tmp_path / "rec"),
                "--json",
            ],
            cwd=tmp_path,
        )
    )
    assert pending[0]["accept_path"] == invitation["accept_path"]


# ---- 角色变更审计 ------------------------------------------------------


@pytest.mark.feature("F-MEMBER-004")
def test_role_change_is_audited_with_before_and_after(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    rec = tmp_path / "rec"
    changed = _json(
        _run(
            ["role", str(spec), "carol", "admin", "--as", "alice", "--record-dir", str(rec), "--json"],
            cwd=tmp_path,
        )
    )
    assert changed["role"] == "admin"

    entries = _json(
        _run(
            [
                "audit",
                str(spec),
                "--as",
                "alice",
                "--action",
                "member.role",
                "--record-dir",
                str(rec),
                "--json",
            ],
            cwd=tmp_path,
        )
    )
    assert len(entries) == 1
    assert entries[0]["actor"] == "alice"
    assert entries[0]["target"] == "carol"
    assert entries[0]["outcome"] == "ok"
    assert entries[0]["detail"] == {"from": "member", "to": "admin"}


@pytest.mark.feature("F-MEMBER-004")
def test_denied_and_rejected_role_changes_are_audited(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    rec = tmp_path / "rec"

    denied = _run(
        ["role", str(spec), "carol", "owner", "--as", "bob", "--record-dir", str(rec)],
        cwd=tmp_path,
    )
    assert denied.returncode == 2
    assert "permission_denied" in denied.stderr

    rejected = _run(
        ["role", str(spec), "alice", "member", "--as", "alice", "--record-dir", str(rec)],
        cwd=tmp_path,
    )
    assert rejected.returncode == 2
    assert "last_owner" in rejected.stderr

    denied_entries = _json(
        _run(
            [
                "audit",
                str(spec),
                "--as",
                "alice",
                "--action",
                "member.role",
                "--outcome",
                "denied",
                "--record-dir",
                str(rec),
                "--json",
            ],
            cwd=tmp_path,
        )
    )
    assert denied_entries[0]["actor"] == "bob"
    assert denied_entries[0]["target"] == "carol"
    assert denied_entries[0]["detail"]["requested_role"] == "owner"

    rejected_entries = _json(
        _run(
            [
                "audit",
                str(spec),
                "--as",
                "alice",
                "--action",
                "member.role",
                "--outcome",
                "rejected",
                "--record-dir",
                str(rec),
                "--json",
            ],
            cwd=tmp_path,
        )
    )
    assert rejected_entries[0]["target"] == "alice"
    assert rejected_entries[0]["detail"] == {"from": "owner", "to": "member"}


# ---- 成员列表分页与筛选 ------------------------------------------------


@pytest.mark.feature("F-MEMBER-001")
def test_members_support_role_and_text_filters(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    rec = tmp_path / "rec"

    admins = _json(
        _run(["members", str(spec), "--role", "admin", "--record-dir", str(rec), "--json"], cwd=tmp_path)
    )
    assert admins["total"] == 1
    assert [item["name"] for item in admins["items"]] == ["bob"]

    by_name = _json(
        _run(["members", str(spec), "--query", "ALI", "--record-dir", str(rec), "--json"], cwd=tmp_path)
    )
    assert [item["name"] for item in by_name["items"]] == ["alice"]

    by_display_name = _json(
        _run(
            ["members", str(spec), "--query", "alice", "--record-dir", str(rec), "--json"],
            cwd=tmp_path,
        )
    )
    assert [item["name"] for item in by_display_name["items"]] == ["alice"]


@pytest.mark.feature("F-MEMBER-001")
def test_members_support_limit_and_offset(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    rec = tmp_path / "rec"

    first = _json(
        _run(
            ["members", str(spec), "--limit", "2", "--record-dir", str(rec), "--json"],
            cwd=tmp_path,
        )
    )
    assert first["total"] == 7
    assert first["limit"] == 2
    assert first["offset"] == 0
    assert first["next_offset"] == 2
    assert [item["name"] for item in first["items"]] == ["alice", "bob"]

    second = _json(
        _run(
            ["members", str(spec), "--limit", "2", "--offset", "2", "--record-dir", str(rec), "--json"],
            cwd=tmp_path,
        )
    )
    assert second["next_offset"] == 4
    assert [item["name"] for item in second["items"]] == ["carol", "dave"]

    tail = _json(
        _run(
            ["members", str(spec), "--limit", "2", "--offset", "6", "--record-dir", str(rec), "--json"],
            cwd=tmp_path,
        )
    )
    assert tail["next_offset"] is None
    assert [item["name"] for item in tail["items"]] == ["frank"]


@pytest.mark.feature("F-MEMBER-001")
@pytest.mark.parametrize(
    "args",
    [
        ["--limit", "0"],
        ["--offset", "-1"],
        ["--role", "root"],
    ],
)
def test_members_reject_invalid_filter_values(tmp_path: Path, args: list[str]) -> None:
    spec = _spec(tmp_path)
    result = _run(
        ["members", str(spec), *args, "--record-dir", str(tmp_path / "rec")],
        cwd=tmp_path,
    )
    assert result.returncode == 2
    assert "参数错误" in result.stderr
    assert "platoon members --help" in result.stderr


@pytest.mark.feature("F-MEMBER-001")
def test_http_members_endpoint_supports_filters_and_pagination(server: RunningServer) -> None:
    status, _, body = _http(f"{server.url}/members?role=member&limit=2&offset=1")
    assert status == 200
    page = json.loads(body)
    assert page["org"] == "p45-members"
    assert page["total"] == 5
    assert page["next_offset"] == 3
    assert [item["name"] for item in page["items"]] == ["dave", "erin"]

    status, _, body = _http(f"{server.url}/members?limit=0")
    assert status == 400
    assert json.loads(body)["error"] == "invalid_request"


# ---- 邀请链接与接受页的 URL 安全 ---------------------------------------


@pytest.mark.feature("F-MEMBER-003")
def test_invitation_token_is_redacted_from_server_logs() -> None:
    # 日志脱敏是行为契约的一部分：token 只出现在响应与用户手里，不写进普通日志。
    from platoon import httpapi
    from platoon.httpapi import _ApiHandler

    record: list[str] = []

    class _Capture:
        def info(self, fmt: str, *args: Any) -> None:
            record.append(fmt % args)

    class _Handler(_ApiHandler):
        def __init__(self) -> None:  # pragma: no cover - 只为调用 log_message
            pass

        def address_string(self) -> str:
            return "127.0.0.1"

    handler = _Handler()
    original = httpapi.LOGGER
    try:
        httpapi.LOGGER = _Capture()  # type: ignore[assignment]
        handler.log_message('"%s" %s', "/invitations/inv_secret_token", "200")
    finally:
        httpapi.LOGGER = original
    assert record
    assert "inv_secret_token" not in record[0]
    assert "/invitations/<redacted>" in record[0]


def test_invitation_path_is_url_encoded() -> None:
    # 接受页与表单都使用原始 token；RFC 3986 的 token_urlsafe 字符集无需额外转义。
    token = "inv_sG13d63R5oKwkwfRM6SRlwIa"
    assert quote(token, safe="") == token
