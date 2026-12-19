#!/usr/bin/env python3
"""P46 成员管理端到端验收：邀请 → 接受页 → 角色/审计 → 分页筛选 → 过期/撤销。

脚本像真实用户一样工作，只通过 ``platoon`` CLI 子进程与 HTTP 请求验证，不 import
``platoon`` 的内部模块：

1. 写入多成员组织声明并用 ``platoon validate`` 校验；
2. 启动 ``platoon serve --port 0``，通过 ``/health`` 探活；
3. owner/admin 签发普通、过期与待撤销邀请；
4. 浏览器打开接受页，检查成员/角色/邀请人/表单，并以表单 ``303`` 接受；
5. 角色变更成功、越权拒绝与最后 owner 保护分别落成可查询的 ``member.role`` 审计；
6. CLI 与 HTTP 的成员分页、按角色/显示名筛选与非法参数；
7. 已接受 ``409``、过期 ``410``、已撤销 ``409``、未知 token ``404``；
8. 停止服务，确认邀请 token 没有出现在服务日志里。

默认从源码树运行（``python -m platoon``）；``--platoon`` 复用已安装 CLI，``--install`` 在临时
venv 里执行 ``install.sh`` 后再验收。默认把 Markdown 报告写到
``docs/acceptance/p46-members-e2e.md``；任何阶段失败返回 1，并尽可能把已完成/失败阶段写进报告。

用法::

    python scripts/members_e2e.py --source
    python scripts/members_e2e.py --install
    python scripts/members_e2e.py --platoon .venv/bin/platoon --json
    python scripts/members_e2e.py --report docs/acceptance/p46-members-e2e.md
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import queue
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http.client import HTTPMessage
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPORT = ROOT / "docs" / "acceptance" / "p46-members-e2e.md"

ORG_YAML = """\
org: ga-members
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
    display_name: Carol Zhang
  erin:
    role: member
  frank:
    role: member
"""

PHASE_TITLES = {
    "prepare": "写入组织声明并校验",
    "serve": "启动 HTTP 服务并通过 /health 探活",
    "invite": "签发待接受邀请（普通/过期/待撤销）",
    "accept": "浏览器接受页：查看邀请并以表单接受",
    "role": "角色变更：成功/越权/最后 owner 保护写入审计",
    "paging": "成员列表：CLI 与 HTTP 分页筛选",
    "states": "邀请状态：已接受 409、过期 410、撤销 409、未知 404",
    "stop": "停止服务并检查邀请 token 未进入日志",
}


@dataclass
class Phase:
    name: str
    title: str
    ok: bool
    detail: str
    duration_s: float


@dataclass
class Context:
    platoon: list[str]
    env: dict[str, str]
    work: Path
    spec: Path
    record_dir: Path
    cli_source: str
    invocation: str = "python scripts/members_e2e.py --source"
    url: str = ""
    proc: subprocess.Popen[str] | None = None
    stderr_lines: list[str] = field(default_factory=list)
    stderr_thread: threading.Thread | None = None
    invitations: dict[str, dict[str, Any]] = field(default_factory=dict)


class Abort(Exception):
    """阶段失败后停止后续依赖步骤。"""


def _clean_env(*, source: bool = False) -> dict[str, str]:
    env = os.environ.copy()
    for name in ("PYTHONPATH", "PYTHONHOME"):
        env.pop(name, None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    if source:
        env["PYTHONPATH"] = str(ROOT / "src")
    return env


def _run(ctx: Context, *args: str, timeout: float = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*ctx.platoon, *args],
        cwd=ctx.work,
        env=ctx.env,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def _output(result: subprocess.CompletedProcess[str]) -> str:
    parts = []
    if result.stdout.strip():
        parts.append(f"stdout:\n{result.stdout.strip()}")
    if result.stderr.strip():
        parts.append(f"stderr:\n{result.stderr.strip()}")
    return "\n".join(parts) or "无输出"


def _json_result(result: subprocess.CompletedProcess[str], what: str) -> Any:
    if result.returncode != 0:
        raise AssertionError(f"{what} 退出码 {result.returncode}：{_output(result)}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"{what} 没有输出 JSON：{_output(result)}") from exc


def _expect(condition: object, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _redact(token: str) -> str:
    return f"{token[:8]}..." if len(token) > 8 else "inv_..."


def _short(text: object, limit: int = 400) -> str:
    value = " ".join(str(text).split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


def _http(
    url: str,
    *,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    follow_redirects: bool = True,
    timeout: float = 10,
) -> tuple[int, HTTPMessage, bytes]:
    request = Request(url, data=data, method=method, headers=headers or {})
    opener = urlopen if follow_redirects else build_opener(_NoRedirect).open
    try:
        with opener(request, timeout=timeout) as response:
            return response.status, response.headers, response.read()
    except HTTPError as exc:
        return exc.code, exc.headers, exc.read()


def _readline(stream: Any, *, timeout: float) -> str:
    lines: queue.Queue[str] = queue.Queue(maxsize=1)
    threading.Thread(target=lambda: lines.put(stream.readline()), daemon=True).start()
    try:
        return lines.get(timeout=timeout)
    except queue.Empty:
        return ""


def _write_spec(work: Path) -> Path:
    spec = work / "org.yaml"
    spec.write_text(ORG_YAML, encoding="utf-8")
    return spec


def _enable_request_logging(work: Path) -> Path:
    """通过 sitecustomize 打开 INFO 日志，让服务真实写出请求行。

    这样脚本不用 import ``platoon`` 内部模块，也能验证 ``/invitations/<token>`` 在日志里被
    脱敏；否则 Python 默认 WARNING 级别会吞掉请求日志，脱敏检查就成了空断言。
    """
    log_dir = work / "logging"
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "sitecustomize.py").write_text(
        "import logging\n"
        "import sys\n"
        "logging.basicConfig(level=logging.INFO, stream=sys.stderr, format='%(message)s')\n",
        encoding="utf-8",
    )
    return log_dir


def _with_logging(env: dict[str, str], log_dir: Path) -> dict[str, str]:
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(log_dir) + (os.pathsep + existing if existing else "")
    return env


def _prepare(ctx: Context) -> tuple[str, dict[str, Any]]:
    summary = _json_result(
        _run(ctx, "validate", str(ctx.spec), "--json"),
        "validate",
    )
    _expect(summary.get("org") == "ga-members", f"组织名不符：{summary.get('org')!r}")
    _expect(summary.get("roles") == ["pm"], f"角色列表不符：{summary.get('roles')!r}")
    expected = ["alice", "bob", "carol", "erin", "frank"]
    _expect(summary.get("members") == expected, f"成员列表不符：{summary.get('members')!r}")
    detail = f"org=ga-members；roles=pm；成员={len(expected)}（owner/admin/member）"
    return detail, {
        "org": summary["org"],
        "roles": summary["roles"],
        "members": summary["members"],
    }


def _serve(ctx: Context) -> tuple[str, dict[str, Any]]:
    ctx.proc = subprocess.Popen(
        [
            *ctx.platoon,
            "serve",
            str(ctx.spec),
            "--record-dir",
            str(ctx.record_dir),
            "--port",
            "0",
            "--json",
        ],
        cwd=ctx.work,
        env=ctx.env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    _expect(ctx.proc.stdout is not None, "服务 stdout 不可用")
    _expect(ctx.proc.stderr is not None, "服务 stderr 不可用")

    def drain() -> None:
        assert ctx.proc is not None
        assert ctx.proc.stderr is not None
        for line in ctx.proc.stderr:
            ctx.stderr_lines.append(line)

    ctx.stderr_thread = threading.Thread(target=drain, daemon=True)
    ctx.stderr_thread.start()

    line = _readline(ctx.proc.stdout, timeout=20)
    _expect(line, "HTTP 服务启动超时：没有收到 listening 输出")
    try:
        info = json.loads(line)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"启动输出不是 JSON：{line!r}") from exc
    _expect(info.get("event") == "listening", f"启动事件不符：{info!r}")
    ctx.url = str(info["url"])

    deadline = time.monotonic() + 20
    status = 0
    health: dict[str, Any] = {}
    while time.monotonic() < deadline:
        try:
            status, _, body = _http(f"{ctx.url}/health", timeout=2)
        except OSError:
            status = 0
            body = b""
        if status == 200:
            try:
                health = json.loads(body)
            except json.JSONDecodeError:
                health = {}
            break
        time.sleep(0.05)
    _expect(status == 200, f"/health 未就绪：status={status}")
    _expect(health.get("org") == "ga-members", f"/health 组织不符：{health!r}")
    detail = f"{ctx.url}；/health 200；org=ga-members；roles={health.get('roles')}"
    return detail, {"url": ctx.url, "health": health}


def _invite_member(
    ctx: Context, name: str, *, role: str = "member", ttl: float | None = None
) -> dict[str, Any]:
    args = [
        "invite",
        str(ctx.spec),
        name,
        "--role",
        role,
        "--as",
        "bob",
        "--record-dir",
        str(ctx.record_dir),
        "--json",
    ]
    if ttl is not None:
        args.extend(["--ttl", str(ttl)])
    invitation = _json_result(_run(ctx, *args), f"invite {name}")
    _expect(invitation.get("name") == name, f"邀请成员名不符：{invitation.get('name')!r}")
    _expect(invitation.get("role") == role, f"邀请角色不符：{invitation.get('role')!r}")
    _expect(invitation.get("status") == "pending", f"邀请状态不符：{invitation.get('status')!r}")
    token = str(invitation.get("token", ""))
    _expect(token.startswith("inv_"), f"邀请 token 格式不符：{token!r}")
    _expect(
        invitation.get("accept_path") == f"/invitations/{token}",
        f"accept_path 不符：{invitation.get('accept_path')!r}",
    )
    ctx.invitations[name] = invitation
    return invitation


def _invite(ctx: Context) -> tuple[str, dict[str, Any]]:
    dave = _invite_member(ctx, "dave")
    grace = _invite_member(ctx, "grace", ttl=1)
    heidi = _invite_member(ctx, "heidi")

    status, _, body = _http(
        f"{ctx.url}{dave['accept_path']}",
        headers={"Accept": "application/json"},
    )
    _expect(status == 200, f"JSON 查询邀请失败：status={status}")
    pending = json.loads(body)
    _expect(pending.get("status") == "pending", f"JSON 邀请状态不符：{pending!r}")
    _expect(pending.get("name") == "dave", f"JSON 邀请成员不符：{pending!r}")

    duplicate = _run(
        ctx,
        "invite",
        str(ctx.spec),
        "bob",
        "--role",
        "member",
        "--as",
        "bob",
        "--record-dir",
        str(ctx.record_dir),
        "--json",
    )
    _expect(duplicate.returncode == 2, f"重复邀请已存在成员应退出 2：{_output(duplicate)}")
    _expect("member_exists" in duplicate.stderr, f"重复邀请错误码不符：{duplicate.stderr!r}")
    _expect("Traceback" not in duplicate.stderr, "重复邀请不应输出 traceback")

    existing = _json_result(
        _run(
            ctx,
            "members",
            str(ctx.spec),
            "--query",
            "bob",
            "--record-dir",
            str(ctx.record_dir),
            "--json",
        ),
        "members --query bob",
    )
    _expect(
        existing.get("total") == 1 and existing["items"][0].get("role") == "admin",
        f"重复邀请改动了既有成员：{existing!r}",
    )

    invalid_role = _run(
        ctx,
        "invite",
        str(ctx.spec),
        "zoe",
        "--role",
        "superuser",
        "--as",
        "bob",
        "--record-dir",
        str(ctx.record_dir),
        "--json",
    )
    _expect(invalid_role.returncode == 2, f"非法邀请角色应退出 2：{_output(invalid_role)}")
    _expect("invalid choice" in invalid_role.stderr, f"非法邀请角色提示不符：{invalid_role.stderr!r}")
    _expect("Traceback" not in invalid_role.stderr, "非法邀请角色不应输出 traceback")

    invalid_ttl = _run(
        ctx,
        "invite",
        str(ctx.spec),
        "zoe",
        "--role",
        "member",
        "--ttl",
        "0",
        "--as",
        "bob",
        "--record-dir",
        str(ctx.record_dir),
        "--json",
    )
    _expect(invalid_ttl.returncode == 2, f"非法 ttl 应退出 2：{_output(invalid_ttl)}")
    _expect("大于 0" in invalid_ttl.stderr, f"非法 ttl 提示不符：{invalid_ttl.stderr!r}")

    detail = (
        "dave/grace/heidi 已签发；JSON 查询 dave 为 pending；重复邀请 member_exists、非法角色/ttl 均退出 2"
    )
    return detail, {
        "dave": {
            "token": _redact(dave["token"]),
            "accept_path": "/invitations/<token>",
            "expires_at": dave["expires_at"],
        },
        "grace": {
            "token": _redact(grace["token"]),
            "ttl_seconds": 1,
            "expires_at": grace["expires_at"],
        },
        "heidi": {
            "token": _redact(heidi["token"]),
            "accept_path": "/invitations/<token>",
        },
        "json_status": pending["status"],
        "boundaries": {
            "duplicate": {"exit_code": duplicate.returncode, "error": "member_exists"},
            "duplicate_member_unchanged": True,
            "invalid_role": {"exit_code": invalid_role.returncode, "error": "invalid choice"},
            "invalid_ttl": {"exit_code": invalid_ttl.returncode, "error": "大于 0"},
        },
    }


def _accept(ctx: Context) -> tuple[str, dict[str, Any]]:
    dave = ctx.invitations["dave"]
    page_url = f"{ctx.url}{dave['accept_path']}"
    status, headers, body = _http(page_url)
    text = body.decode("utf-8")
    _expect(status == 200, f"接受页状态不符：{status}")
    _expect(
        headers.get("Content-Type", "").startswith("text/html"),
        f"接受页 Content-Type 不符：{headers.get('Content-Type')!r}",
    )
    _expect(headers.get("Cache-Control") == "no-store", "接受页缺少 Cache-Control: no-store")
    _expect(headers.get("X-Content-Type-Options") == "nosniff", "接受页缺少 nosniff")
    _expect("Platoon 组织邀请" in text, "接受页缺少标题")
    _expect("dave" in text, "接受页缺少成员名")
    _expect("member" in text, "接受页缺少角色")
    _expect("bob" in text, "接受页缺少邀请人")
    _expect("待接受" in text, "接受页缺少 pending 状态")
    _expect(
        f'action="{dave["accept_path"]}/accept"' in text,
        "接受页表单 action 不符",
    )

    accept_url = f"{page_url}/accept"
    status, headers, _ = _http(
        accept_url,
        method="POST",
        data=b"",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        follow_redirects=False,
    )
    _expect(status == 303, f"表单接受状态不符：{status}")
    _expect(headers.get("Location") == dave["accept_path"], "表单接受跳转地址不符")

    status, _, body = _http(page_url)
    text = body.decode("utf-8")
    _expect(status == 200 and "已接受" in text, "接受后页面没有显示已接受")
    _expect("接受邀请" not in text, "接受后页面仍显示接受按钮")

    members = _json_result(
        _run(
            ctx,
            "members",
            str(ctx.spec),
            "--query",
            "dave",
            "--record-dir",
            str(ctx.record_dir),
            "--json",
        ),
        "members --query dave",
    )
    _expect(members.get("total") == 1, f"dave 未入册：{members!r}")
    member = members["items"][0]
    _expect(member.get("role") == "member", f"dave 角色不符：{member!r}")
    _expect(member.get("invited_by") == "bob", f"dave 邀请人不符：{member!r}")

    detail = "接受页 200/HTML/no-store；表单接受 303 跳回页面；页面显示已接受；dave 入册"
    return detail, {
        "page_status": 200,
        "content_type": "text/html",
        "cache_control": "no-store",
        "form_status": 303,
        "redirect": "/invitations/<token>",
        "member": {
            "name": member["name"],
            "role": member["role"],
            "invited_by": member["invited_by"],
        },
    }


def _audit_entry(entries: list[dict[str, Any]], *, target: str, outcome: str) -> dict[str, Any]:
    for entry in entries:
        if (
            entry.get("action") == "member.role"
            and entry.get("target") == target
            and entry.get("outcome") == outcome
        ):
            return entry
    raise AssertionError(f"没有找到 target={target} outcome={outcome} 的 member.role 审计：{entries!r}")


def _role(ctx: Context) -> tuple[str, dict[str, Any]]:
    promoted = _json_result(
        _run(
            ctx,
            "role",
            str(ctx.spec),
            "dave",
            "admin",
            "--as",
            "alice",
            "--record-dir",
            str(ctx.record_dir),
            "--json",
        ),
        "role dave admin",
    )
    _expect(promoted.get("role") == "admin", f"dave 角色未更新：{promoted!r}")

    denied = _run(
        ctx,
        "role",
        str(ctx.spec),
        "carol",
        "owner",
        "--as",
        "bob",
        "--record-dir",
        str(ctx.record_dir),
        "--json",
    )
    _expect(denied.returncode == 2, f"admin 越权改角色应退出 2：{_output(denied)}")
    _expect("permission_denied" in denied.stderr, f"越权错误码不符：{denied.stderr!r}")

    rejected = _run(
        ctx,
        "role",
        str(ctx.spec),
        "alice",
        "member",
        "--as",
        "alice",
        "--record-dir",
        str(ctx.record_dir),
        "--json",
    )
    _expect(rejected.returncode == 2, f"最后 owner 保护应退出 2：{_output(rejected)}")
    _expect("last_owner" in rejected.stderr, f"最后 owner 错误码不符：{rejected.stderr!r}")

    unknown = _run(
        ctx,
        "role",
        str(ctx.spec),
        "nobody",
        "admin",
        "--as",
        "alice",
        "--record-dir",
        str(ctx.record_dir),
        "--json",
    )
    _expect(unknown.returncode == 2, f"未知成员改角色应退出 2：{_output(unknown)}")
    _expect("member_not_found" in unknown.stderr, f"未知成员错误码不符：{unknown.stderr!r}")
    _expect("Traceback" not in unknown.stderr, "未知成员改角色不应输出 traceback")

    invalid_role = _run(
        ctx,
        "role",
        str(ctx.spec),
        "carol",
        "superuser",
        "--as",
        "alice",
        "--record-dir",
        str(ctx.record_dir),
        "--json",
    )
    _expect(invalid_role.returncode == 2, f"非法角色值应退出 2：{_output(invalid_role)}")
    _expect(
        "invalid choice" in invalid_role.stderr,
        f"非法角色值提示不符：{invalid_role.stderr!r}",
    )

    entries = _json_result(
        _run(
            ctx,
            "audit",
            str(ctx.spec),
            "--as",
            "alice",
            "--action",
            "member.role",
            "--json",
        ),
        "audit --action member.role",
    )
    _expect(isinstance(entries, list) and entries, "member.role 审计为空")
    ok_entry = _audit_entry(entries, target="dave", outcome="ok")
    _expect(ok_entry.get("detail") == {"from": "member", "to": "admin"}, f"成功审计细节不符：{ok_entry!r}")
    denied_entry = _audit_entry(entries, target="carol", outcome="denied")
    _expect(denied_entry.get("actor") == "bob", f"越权审计操作者不符：{denied_entry!r}")
    _expect(
        denied_entry.get("detail", {}).get("requested_role") == "owner",
        f"越权审计缺少 requested_role：{denied_entry!r}",
    )
    rejected_entry = _audit_entry(entries, target="alice", outcome="rejected")
    _expect(
        rejected_entry.get("detail") == {"from": "owner", "to": "member"},
        f"最后 owner 审计细节不符：{rejected_entry!r}",
    )

    denied_only = _json_result(
        _run(
            ctx,
            "audit",
            str(ctx.spec),
            "--as",
            "alice",
            "--action",
            "member.role",
            "--outcome",
            "denied",
            "--json",
        ),
        "audit --outcome denied",
    )
    _expect(len(denied_only) == 1 and denied_only[0]["target"] == "carol", f"审计过滤不符：{denied_only!r}")

    detail = (
        "dave member→admin；bob 越权改 carol 被拒（denied）；"
        "alice 降级唯一 owner 被拒（rejected）；未知成员/非法角色值与审计过滤均符合契约"
    )
    return detail, {
        "ok": {"target": "dave", "detail": ok_entry["detail"]},
        "denied": {
            "target": "carol",
            "actor": denied_entry.get("actor"),
            "requested_role": denied_entry.get("detail", {}).get("requested_role"),
        },
        "rejected": {"target": "alice", "detail": rejected_entry["detail"]},
        "boundaries": {
            "unknown_member": {"exit_code": unknown.returncode, "error": "member_not_found"},
            "invalid_role": {"exit_code": invalid_role.returncode, "error": "invalid choice"},
        },
    }


def _paging(ctx: Context) -> tuple[str, dict[str, Any]]:
    role_page = _json_result(
        _run(
            ctx,
            "members",
            str(ctx.spec),
            "--role",
            "admin",
            "--record-dir",
            str(ctx.record_dir),
            "--json",
        ),
        "members --role admin",
    )
    _expect(role_page.get("total") == 2, f"admin 总数不符：{role_page!r}")
    _expect(
        [item["name"] for item in role_page["items"]] == ["bob", "dave"],
        f"admin 列表不符：{role_page!r}",
    )

    first = _json_result(
        _run(
            ctx,
            "members",
            str(ctx.spec),
            "--limit",
            "2",
            "--offset",
            "0",
            "--record-dir",
            str(ctx.record_dir),
            "--json",
        ),
        "members --limit 2 --offset 0",
    )
    _expect(first.get("total") == 6, f"成员总数不符：{first!r}")
    _expect([item["name"] for item in first["items"]] == ["alice", "bob"], f"第一页不符：{first!r}")
    _expect(first.get("next_offset") == 2, f"第一页 next_offset 不符：{first!r}")

    last = _json_result(
        _run(
            ctx,
            "members",
            str(ctx.spec),
            "--limit",
            "2",
            "--offset",
            "4",
            "--record-dir",
            str(ctx.record_dir),
            "--json",
        ),
        "members --limit 2 --offset 4",
    )
    _expect([item["name"] for item in last["items"]] == ["erin", "frank"], f"末页不符：{last!r}")
    _expect(last.get("next_offset") is None, f"末页 next_offset 应为 null：{last!r}")

    by_display = _json_result(
        _run(
            ctx,
            "members",
            str(ctx.spec),
            "--query",
            "zhang",
            "--record-dir",
            str(ctx.record_dir),
            "--json",
        ),
        "members --query zhang",
    )
    _expect(by_display.get("total") == 1, f"显示名筛选数量不符：{by_display!r}")
    _expect(by_display["items"][0]["name"] == "carol", f"显示名筛选结果不符：{by_display!r}")

    past_end = _json_result(
        _run(
            ctx,
            "members",
            str(ctx.spec),
            "--limit",
            "2",
            "--offset",
            "99",
            "--record-dir",
            str(ctx.record_dir),
            "--json",
        ),
        "members --offset 99",
    )
    _expect(past_end.get("items") == [], f"越界 offset 应返回空页：{past_end!r}")
    _expect(past_end.get("total") == 6, f"越界 offset 应保留总数：{past_end!r}")
    _expect(past_end.get("next_offset") is None, f"越界 offset 的 next_offset 应为 null：{past_end!r}")

    miss = _json_result(
        _run(
            ctx,
            "members",
            str(ctx.spec),
            "--query",
            "zzz",
            "--record-dir",
            str(ctx.record_dir),
            "--json",
        ),
        "members --query zzz",
    )
    _expect(miss.get("total") == 0 and miss.get("items") == [], f"无命中查询应返回空列表：{miss!r}")

    status, _, body = _http(f"{ctx.url}/members?{urlencode({'role': 'member', 'limit': 2})}")
    _expect(status == 200, f"HTTP /members 状态不符：{status}")
    http_page = json.loads(body)
    _expect(http_page.get("total") == 3, f"HTTP member 总数不符：{http_page!r}")
    _expect(
        [item["name"] for item in http_page["items"]] == ["carol", "erin"],
        f"HTTP 第一页不符：{http_page!r}",
    )
    _expect(http_page.get("next_offset") == 2, f"HTTP next_offset 不符：{http_page!r}")

    status, _, body = _http(f"{ctx.url}/members?{urlencode({'query': 'ZHANG'})}")
    _expect(status == 200, f"HTTP query 状态不符：{status}")
    http_query = json.loads(body)
    _expect(
        http_query.get("total") == 1 and http_query["items"][0]["name"] == "carol",
        f"HTTP query 不符：{http_query!r}",
    )

    status, _, body = _http(f"{ctx.url}/members?limit=0")
    _expect(status == 400, f"HTTP 非法 limit 状态不符：{status}")
    _expect(json.loads(body).get("error") == "invalid_request", f"HTTP 非法 limit 错误码不符：{body!r}")

    status, _, body = _http(f"{ctx.url}/members?limit=-1")
    _expect(status == 400, f"HTTP 负数 limit 状态不符：{status}")
    _expect(json.loads(body).get("error") == "invalid_request", f"HTTP 负数 limit 错误码不符：{body!r}")

    status, _, body = _http(f"{ctx.url}/members?{urlencode({'offset': 99})}")
    _expect(status == 200, f"HTTP 越界 offset 状态不符：{status}")
    http_past_end = json.loads(body)
    _expect(http_past_end.get("items") == [], f"HTTP 越界 offset 应返回空页：{http_past_end!r}")
    _expect(http_past_end.get("total") == 6, f"HTTP 越界 offset 应保留总数：{http_past_end!r}")

    bad = _run(
        ctx,
        "members",
        str(ctx.spec),
        "--limit",
        "0",
        "--record-dir",
        str(ctx.record_dir),
        "--json",
    )
    _expect(bad.returncode == 2, f"CLI 非法 limit 应退出 2：{_output(bad)}")
    _expect("必须是正整数" in bad.stderr, f"CLI 非法 limit 提示不符：{bad.stderr!r}")

    detail = (
        "CLI role=admin 2 人；limit/offset 第一页 next_offset=2、末页 null；"
        "显示名 zhang 命中 carol；越界 offset/无命中查询返回空页；"
        "HTTP 分页与 limit=0/-1 的 400 校验一致"
    )
    return detail, {
        "cli_role_total": role_page["total"],
        "cli_first_page": [item["name"] for item in first["items"]],
        "cli_next_offset": first["next_offset"],
        "cli_last_page": [item["name"] for item in last["items"]],
        "cli_query_total": by_display["total"],
        "cli_offset_past_end": {
            "items": len(past_end["items"]),
            "total": past_end["total"],
            "next_offset": past_end["next_offset"],
        },
        "cli_query_miss_total": miss["total"],
        "http_role_total": http_page["total"],
        "http_next_offset": http_page["next_offset"],
        "http_query_total": http_query["total"],
        "http_offset_past_end_items": len(http_past_end["items"]),
        "http_offset_past_end_total": http_past_end["total"],
        "invalid_limit_status": 400,
        "invalid_negative_limit_status": 400,
    }


def _states(ctx: Context) -> tuple[str, dict[str, Any]]:
    dave = ctx.invitations["dave"]
    grace = ctx.invitations["grace"]
    heidi = ctx.invitations["heidi"]
    deadline = time.monotonic() + 3.0
    while True:
        status, _, body = _http(f"{ctx.url}{grace['accept_path']}")
        text = body.decode("utf-8")
        if status == 200 and "已过期" in text:
            break
        _expect(time.monotonic() < deadline, f"过期接受页未显示已过期：{status} {text!r}")
        time.sleep(0.02)

    expired_list = _json_result(
        _run(
            ctx,
            "invitations",
            str(ctx.spec),
            "--status",
            "expired",
            "--as",
            "alice",
            "--record-dir",
            str(ctx.record_dir),
            "--json",
        ),
        "invitations --status expired",
    )
    _expect(
        any(item.get("token") == grace["token"] for item in expired_list),
        f"过期邀请未出现在 expired 列表：{expired_list!r}",
    )

    status, _, body = _http(
        f"{ctx.url}{grace['accept_path']}/accept?format=json",
        method="POST",
        data=b"",
    )
    _expect(status == 410, f"过期邀请应返回 410：{status}")
    _expect(json.loads(body).get("error") == "invitation_expired", f"过期错误码不符：{body!r}")

    status, _, body = _http(
        f"{ctx.url}{dave['accept_path']}/accept?format=json",
        method="POST",
        data=b"",
    )
    _expect(status == 409, f"已接受邀请应返回 409：{status}")
    _expect(json.loads(body).get("error") == "invitation_not_pending", f"已接受错误码不符：{body!r}")

    revoked = _json_result(
        _run(
            ctx,
            "revoke",
            str(ctx.spec),
            heidi["token"],
            "--as",
            "bob",
            "--record-dir",
            str(ctx.record_dir),
            "--json",
        ),
        "revoke heidi",
    )
    _expect(revoked.get("status") == "revoked", f"撤销状态不符：{revoked!r}")

    status, _, body = _http(f"{ctx.url}{heidi['accept_path']}")
    text = body.decode("utf-8")
    _expect(status == 200 and "已撤销" in text, f"撤销接受页未显示已撤销：{status}")

    status, _, body = _http(
        f"{ctx.url}{heidi['accept_path']}/accept?format=json",
        method="POST",
        data=b"",
    )
    _expect(status == 409, f"已撤销邀请应返回 409：{status}")
    _expect(json.loads(body).get("error") == "invitation_not_pending", f"撤销错误码不符：{body!r}")

    revoke_again = _run(
        ctx,
        "revoke",
        str(ctx.spec),
        heidi["token"],
        "--as",
        "bob",
        "--record-dir",
        str(ctx.record_dir),
        "--json",
    )
    _expect(revoke_again.returncode == 2, f"重复撤销应退出 2：{_output(revoke_again)}")
    _expect(
        "invitation_not_pending" in revoke_again.stderr,
        f"重复撤销错误码不符：{revoke_again.stderr!r}",
    )
    _expect("Traceback" not in revoke_again.stderr, "重复撤销不应输出 traceback")

    unknown_revoke = _run(
        ctx,
        "revoke",
        str(ctx.spec),
        "inv_missing",
        "--as",
        "bob",
        "--record-dir",
        str(ctx.record_dir),
        "--json",
    )
    _expect(unknown_revoke.returncode == 2, f"撤销未知邀请应退出 2：{_output(unknown_revoke)}")
    _expect(
        "invitation_not_found" in unknown_revoke.stderr,
        f"撤销未知邀请错误码不符：{unknown_revoke.stderr!r}",
    )

    status, _, body = _http(
        f"{ctx.url}/invitations/inv_missing",
        headers={"Accept": "application/json"},
    )
    _expect(status == 404, f"未知 token 应返回 404：{status}")
    _expect(json.loads(body).get("error") == "invitation_not_found", f"未知 token 错误码不符：{body!r}")

    detail = (
        "accepted→409；expired→410 且页面显示已过期；revoked→409 且页面显示已撤销；"
        "unknown→404；重复撤销 not_pending、未知撤销 not_found 均退出 2"
    )
    return detail, {
        "accepted": 409,
        "expired": 410,
        "revoked": 409,
        "unknown": 404,
        "expired_page": "已过期",
        "revoked_page": "已撤销",
        "revoke_again": {"exit_code": revoke_again.returncode, "error": "invitation_not_pending"},
        "unknown_revoke": {"exit_code": unknown_revoke.returncode, "error": "invitation_not_found"},
    }


def _stop(ctx: Context) -> tuple[str, dict[str, Any]]:
    proc = ctx.proc
    if proc is None:
        return "服务未启动", {"started": False}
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
    code = proc.returncode
    if ctx.stderr_thread is not None:
        ctx.stderr_thread.join(timeout=2)
    for stream in (proc.stdout, proc.stderr):
        if stream is not None:
            with contextlib.suppress(OSError):
                stream.close()
    log = "".join(ctx.stderr_lines)
    invitation_lines = [line for line in ctx.stderr_lines if "/invitations/" in line]
    _expect(invitation_lines, "服务日志没有捕获到邀请请求，无法验证 token 脱敏")
    leaked = [token for token in ctx.invitations.values() if token["token"] in log]
    _expect(not leaked, f"服务日志泄露了邀请 token：{_redact(leaked[0]['token']) if leaked else ''}")
    _expect(
        all("/invitations/<redacted>" in line for line in invitation_lines),
        f"邀请请求日志未使用脱敏占位符：{invitation_lines[0]!r}",
    )
    detail = (
        f"退出码={code}；捕获 stderr {len(ctx.stderr_lines)} 行，其中邀请请求 "
        f"{len(invitation_lines)} 行；token 未出现，路径已脱敏为 /invitations/<redacted>"
    )
    return detail, {
        "started": True,
        "exit_code": code,
        "stderr_lines": len(ctx.stderr_lines),
        "invitation_log_lines": len(invitation_lines),
        "redacted": True,
        "token_leaked": False,
    }


def _git(*args: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return result.stdout.strip() or "unknown"


def _sanitize(text: str, work: Path) -> str:
    return text.replace(str(work), "<work>").replace(str(ROOT), ".").replace("|", "\\|").replace("\n", " ")


def _render(
    phases: list[Phase],
    evidence: dict[str, Any],
    *,
    ctx: Context | None,
    work: Path,
    started: float,
) -> str:
    passed = sum(1 for phase in phases if phase.ok)
    status = "通过" if passed == len(phases) else "失败"
    now = datetime.now(UTC).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    commit = _git("rev-parse", "--short", "HEAD")
    cli_source = ctx.cli_source if ctx is not None else "未确定"
    serve = evidence.get("serve", {})
    invite = evidence.get("invite", {})
    accept = evidence.get("accept", {})
    role = evidence.get("role", {})
    paging = evidence.get("paging", {})
    states = evidence.get("states", {})
    stop = evidence.get("stop", {})

    lines = [
        "# P46 成员管理端到端验收：邀请 → 接受页 → 角色/审计 → 分页筛选 → 过期/撤销",
        "",
        f"> 生成时间：{now}",
        f"> 分支 / 提交：`{branch}` / `{commit}`",
        f"> 环境：Python {platform.python_version()}，{platform.system()} {platform.release()}",
        f"> CLI：{cli_source}",
        f"> 命令：`{ctx.invocation if ctx is not None else 'python scripts/members_e2e.py --source'}`",
        f"> 结论：**{status}**（{passed}/{len(phases)}）",
        "",
        "## 验收阶段",
        "",
        "| 阶段 | 用户操作 | 结果 | 证据 | 耗时 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for phase in phases:
        outcome = "通过" if phase.ok else "失败"
        lines.append(
            f"| {phase.name} | {_sanitize(phase.title, work)} | {outcome} | "
            f"{_sanitize(phase.detail, work)} | {phase.duration_s:.2f}s |"
        )

    ok_role = role.get("ok", {})
    denied_role = role.get("denied", {})
    rejected_role = role.get("rejected", {})
    ok_detail = ok_role.get("detail", {})
    rejected_detail = rejected_role.get("detail", {})
    accepted_member = accept.get("member", {})
    invite_boundaries = invite.get("boundaries", {})
    role_boundaries = role.get("boundaries", {})
    evidence_rows = [
        (
            "服务与探活",
            f"`{serve.get('url', '—')}`，`/health` 返回 `{serve.get('health', {}).get('org', '—')}`",
        ),
        (
            "邀请",
            f"dave/grace/heidi 均 `pending`；dave JSON 查询 `{invite.get('json_status', '—')}`",
        ),
        (
            "邀请边界",
            f"重复邀请 `{invite_boundaries.get('duplicate', {}).get('error', '—')}`；"
            f"非法角色 `{invite_boundaries.get('invalid_role', {}).get('error', '—')}`；"
            f"非法 ttl `{invite_boundaries.get('invalid_ttl', {}).get('error', '—')}`",
        ),
        (
            "接受页",
            f"`{accept.get('page_status', '—')}` `{accept.get('content_type', '—')}`，"
            f"`{accept.get('cache_control', '—')}`",
        ),
        (
            "表单接受",
            f"`{accept.get('form_status', '—')}` 跳回 `{accept.get('redirect', '—')}`",
        ),
        (
            "接受后成员",
            f"`{accepted_member.get('name', '—')}` / `{accepted_member.get('role', '—')}` / "
            f"invited_by `{accepted_member.get('invited_by', '—')}`",
        ),
        (
            "角色审计 ok",
            f"`{ok_role.get('target', '—')}`：`{ok_detail.get('from', '—')} → {ok_detail.get('to', '—')}`",
        ),
        (
            "角色审计 denied",
            f"`{denied_role.get('target', '—')}`；"
            f"`requested_role={denied_role.get('requested_role', '—')}`；"
            f"actor=`{denied_role.get('actor', '—')}`",
        ),
        (
            "角色审计 rejected",
            f"`{rejected_role.get('target', '—')}`："
            f"`{rejected_detail.get('from', '—')} → {rejected_detail.get('to', '—')}`",
        ),
        (
            "角色边界",
            f"未知成员 `{role_boundaries.get('unknown_member', {}).get('error', '—')}`；"
            f"非法角色 `{role_boundaries.get('invalid_role', {}).get('error', '—')}`",
        ),
        (
            "CLI 分页",
            f"role=admin `{paging.get('cli_role_total', '—')}` 人；"
            f"首页 `{paging.get('cli_first_page', '—')}`，"
            f"next=`{paging.get('cli_next_offset', '—')}`；"
            f"末页 `{paging.get('cli_last_page', '—')}`",
        ),
        (
            "显示名筛选",
            f"CLI 命中 `{paging.get('cli_query_total', '—')}` 人；"
            f"HTTP 命中 `{paging.get('http_query_total', '—')}` 人",
        ),
        (
            "HTTP 分页",
            f"role=member `{paging.get('http_role_total', '—')}` 人，"
            f"next=`{paging.get('http_next_offset', '—')}`；"
            f"非法 limit=`{paging.get('invalid_limit_status', '—')}`",
        ),
        (
            "分页边界",
            f"CLI 越界 offset 返回 `{paging.get('cli_offset_past_end', {}).get('items', '—')}` 条 / "
            f"total=`{paging.get('cli_offset_past_end', {}).get('total', '—')}`；"
            f"无命中 total=`{paging.get('cli_query_miss_total', '—')}`；"
            f"HTTP 越界 `{paging.get('http_offset_past_end_items', '—')}` 条；"
            f"负数 limit=`{paging.get('invalid_negative_limit_status', '—')}`",
        ),
        (
            "邀请状态",
            f"已接受 `{states.get('accepted', '—')}`；"
            f"过期 `{states.get('expired', '—')}`；"
            f"撤销 `{states.get('revoked', '—')}`；"
            f"未知 `{states.get('unknown', '—')}`",
        ),
        (
            "撤销边界",
            f"重复撤销 `{states.get('revoke_again', {}).get('error', '—')}`；"
            f"未知撤销 `{states.get('unknown_revoke', {}).get('error', '—')}`",
        ),
        (
            "日志脱敏",
            f"邀请请求日志 `{stop.get('invitation_log_lines', '—')}` 行，"
            f"已脱敏 `{stop.get('redacted', '—')}`，"
            f"token 泄露 `{stop.get('token_leaked', '—')}`",
        ),
    ]
    lines.extend(
        [
            "",
            "## 关键证据",
            "",
            "| 检查项 | 实际结果 |",
            "| --- | --- |",
            *(f"| {label} | {value} |" for label, value in evidence_rows),
            "",
            "## 复现",
            "",
            "```bash",
            "python scripts/members_e2e.py --source     # 快速：源码树 CLI",
            "python scripts/members_e2e.py --install    # 完整：临时 venv 执行 install.sh",
            "python scripts/members_e2e.py --platoon .venv/bin/platoon",
            "```",
            "",
            "脚本在临时目录中创建 org.yaml、recordings 与服务进程，不会改写仓库里的示例或录制；",
            "所有成员操作都通过真实 CLI 子进程完成，邀请页通过 HTTP 请求验证。",
            "",
            f"本次验收总耗时：{time.monotonic() - started:.1f}s。",
            "",
            "## 结论",
            "",
            "- 邀请接受页覆盖浏览器表单与 JSON 查询，接受后成员立即可查。",
            "- 重复邀请、非法角色与非法 ttl 都返回稳定错误码，不产生 traceback。",
            "- 角色变更的成功、越权与最后 owner 保护都能按 `member.role` 追溯。",
            "- 成员列表在 CLI 与 HTTP 上使用同一份分页/筛选契约，越界 offset 返回空页但保留总数。",
            "- 已接受、过期、已撤销与未知 token 的 HTTP 状态稳定，重复/未知撤销返回稳定错误码。",
            "- 服务日志未出现邀请 token。",
            "",
        ]
    )
    return "\n".join(lines)


def _install_cli(work: Path, python: Path, timeout: float) -> tuple[list[str], str]:
    venv = work / "venv"
    result = subprocess.run(
        [
            str(ROOT / "install.sh"),
            "--venv",
            str(venv),
            "--python",
            str(python),
            "--no-smoke",
        ],
        cwd=ROOT,
        env=_clean_env(),
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(f"install.sh 失败（退出码 {result.returncode}）：{_output(result)}")
    directory = "Scripts" if os.name == "nt" else "bin"
    suffix = ".exe" if os.name == "nt" else ""
    binary = venv / directory / f"platoon{suffix}"
    _expect(binary.is_file(), f"安装后找不到 platoon：{binary}")
    return [str(binary)], f"`install.sh` 安装（{venv}）"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="P46 成员管理端到端验收：邀请 → 接受页 → 角色/审计 → 分页筛选 → 过期/撤销"
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--source", action="store_true", help="用当前源码树的 python -m platoon（默认）")
    source.add_argument("--install", action="store_true", help="在临时 venv 执行 install.sh 后验收")
    parser.add_argument("--platoon", type=Path, help="复用已安装的 platoon，跳过源码/安装模式")
    parser.add_argument("--python", type=Path, default=Path(sys.executable), help="--install 使用的 Python")
    parser.add_argument("--workdir", type=Path, help="保留工作目录（org/recordings）；默认使用临时目录")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT, help="Markdown 报告路径")
    parser.add_argument("--timeout", type=float, default=60, help="单步 CLI 超时秒数")
    parser.add_argument("--json", action="store_true", help="向 stdout 输出 JSON 摘要")
    args = parser.parse_args(argv)

    started = time.monotonic()
    work_dir: tempfile.TemporaryDirectory[str] | None = None
    if args.workdir is not None:
        work = args.workdir.resolve()
        work.mkdir(parents=True, exist_ok=True)
    else:
        work_dir = tempfile.TemporaryDirectory(prefix="platoon-p46-members-")
        work = Path(work_dir.name)

    ctx: Context | None = None
    phases: dict[str, Phase] = {}
    evidence: dict[str, Any] = {}

    def step(name: str, func: Any) -> None:
        phase_started = time.monotonic()
        try:
            detail, values = func()
        except Exception as exc:
            phases[name] = Phase(
                name, PHASE_TITLES[name], False, _short(exc), time.monotonic() - phase_started
            )
            raise Abort(name) from exc
        phases[name] = Phase(name, PHASE_TITLES[name], True, detail, time.monotonic() - phase_started)
        evidence[name] = values

    try:
        spec = _write_spec(work)
        record_dir = work / "recordings"
        log_dir = _enable_request_logging(work)
        if args.platoon is not None:
            platoon = [str(args.platoon.resolve())]
            env = _with_logging(_clean_env(), log_dir)
            cli_source = f"复用已安装 CLI `{args.platoon.resolve()}`"
            invocation = f"python scripts/members_e2e.py --platoon {args.platoon.resolve()}"
        elif args.install:
            platoon, cli_source = _install_cli(work, args.python.resolve(), max(args.timeout * 3, 300))
            env = _with_logging(_clean_env(), log_dir)
            invocation = "python scripts/members_e2e.py --install"
        else:
            platoon = [sys.executable, "-m", "platoon"]
            env = _with_logging(_clean_env(source=True), log_dir)
            cli_source = "源码树 `python -m platoon`（PYTHONPATH=src）"
            invocation = "python scripts/members_e2e.py --source"

        ctx = Context(
            platoon=platoon,
            env=env,
            work=work,
            spec=spec,
            record_dir=record_dir,
            cli_source=cli_source,
            invocation=invocation,
        )

        step("prepare", lambda: _prepare(ctx))
        step("serve", lambda: _serve(ctx))
        step("invite", lambda: _invite(ctx))
        step("accept", lambda: _accept(ctx))
        step("role", lambda: _role(ctx))
        step("paging", lambda: _paging(ctx))
        step("states", lambda: _states(ctx))
        step("stop", lambda: _stop(ctx))
    except Abort:
        pass
    finally:
        if "stop" not in phases and ctx is not None:
            stop_started = time.monotonic()
            try:
                detail, values = _stop(ctx)
            except Exception as exc:
                phases["stop"] = Phase(
                    "stop", PHASE_TITLES["stop"], False, _short(exc), time.monotonic() - stop_started
                )
            else:
                phases["stop"] = Phase(
                    "stop", PHASE_TITLES["stop"], True, detail, time.monotonic() - stop_started
                )
                evidence["stop"] = values

    for name in PHASE_TITLES:
        if name not in phases:
            phases[name] = Phase(name, PHASE_TITLES[name], False, "上游阶段失败", 0.0)
    ordered = [phases[name] for name in PHASE_TITLES]

    report = args.report
    try:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(
            _render(ordered, evidence, ctx=ctx, work=work, started=started),
            encoding="utf-8",
        )
    except OSError as exc:
        print(f"无法写入报告 {report}：{exc}", file=sys.stderr)

    ok = all(phase.ok for phase in ordered)
    summary = {
        "ok": ok,
        "phases": [
            {
                "name": phase.name,
                "title": phase.title,
                "ok": phase.ok,
                "detail": phase.detail,
                "duration_s": round(phase.duration_s, 3),
            }
            for phase in ordered
        ],
        "evidence": evidence,
        "cli": {
            "source": cli_source if ctx is not None else "未确定",
            "command": ctx.platoon if ctx is not None else [],
        },
        "report": str(report),
    }
    if work_dir is not None:
        work_dir.cleanup()

    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(f"验收报告：{report}")
        print(f"结果：{sum(1 for phase in ordered if phase.ok)}/{len(ordered)} 阶段通过")
        for phase in ordered:
            if not phase.ok:
                print(f"FAIL {phase.name}: {phase.detail}", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
