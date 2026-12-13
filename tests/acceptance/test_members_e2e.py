"""P46 成员管理端到端验收脚本：邀请 → 接受页 → 角色/审计 → 分页筛选 → 过期/撤销。

用例只执行 ``scripts/members_e2e.py --source``，由脚本像真实用户一样启动 ``platoon serve``、
调用 CLI 子进程并发送 HTTP 请求；不 import ``platoon`` 的内部模块，也不使用 e2e harness。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "members_e2e.py"


@pytest.mark.feature("F-MEMBER-003")
def test_members_e2e_covers_invitation_acceptance_audit_and_paging(tmp_path: Path) -> None:
    report = tmp_path / "p46-members-e2e.md"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--source",
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=180,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True

    phases = {phase["name"]: phase for phase in summary["phases"]}
    assert set(phases) == {"prepare", "serve", "invite", "accept", "role", "paging", "states", "stop"}
    assert all(phase["ok"] for phase in phases.values()), phases

    evidence = summary["evidence"]
    assert evidence["invite"]["boundaries"] == {
        "duplicate": {"exit_code": 2, "error": "member_exists"},
        "duplicate_member_unchanged": True,
        "invalid_role": {"exit_code": 2, "error": "invalid choice"},
        "invalid_ttl": {"exit_code": 2, "error": "大于 0"},
    }

    assert evidence["accept"]["form_status"] == 303
    assert evidence["accept"]["member"] == {"name": "dave", "role": "member", "invited_by": "bob"}

    assert evidence["role"]["ok"] == {"target": "dave", "detail": {"from": "member", "to": "admin"}}
    assert evidence["role"]["denied"]["requested_role"] == "owner"
    assert evidence["role"]["denied"]["actor"] == "bob"
    assert evidence["role"]["rejected"] == {
        "target": "alice",
        "detail": {"from": "owner", "to": "member"},
    }
    assert evidence["role"]["boundaries"] == {
        "unknown_member": {"exit_code": 2, "error": "member_not_found"},
        "invalid_role": {"exit_code": 2, "error": "invalid choice"},
    }

    assert evidence["paging"]["cli_next_offset"] == 2
    assert evidence["paging"]["cli_last_page"] == ["erin", "frank"]
    assert evidence["paging"]["cli_offset_past_end"] == {
        "items": 0,
        "total": 6,
        "next_offset": None,
    }
    assert evidence["paging"]["cli_query_miss_total"] == 0
    assert evidence["paging"]["http_role_total"] == 3
    assert evidence["paging"]["http_offset_past_end_items"] == 0
    assert evidence["paging"]["http_offset_past_end_total"] == 6
    assert evidence["paging"]["invalid_limit_status"] == 400
    assert evidence["paging"]["invalid_negative_limit_status"] == 400

    assert evidence["states"]["accepted"] == 409
    assert evidence["states"]["expired"] == 410
    assert evidence["states"]["revoked"] == 409
    assert evidence["states"]["unknown"] == 404
    assert evidence["states"]["revoke_again"] == {
        "exit_code": 2,
        "error": "invitation_not_pending",
    }
    assert evidence["states"]["unknown_revoke"] == {
        "exit_code": 2,
        "error": "invitation_not_found",
    }

    assert evidence["stop"]["invitation_log_lines"] > 0
    assert evidence["stop"]["redacted"] is True
    assert evidence["stop"]["token_leaked"] is False

    text = report.read_text(encoding="utf-8")
    for needle in (
        "邀请 → 接受页 → 角色/审计 → 分页筛选 → 过期/撤销",
        "浏览器接受页：查看邀请并以表单接受",
        "邀请边界",
        "角色审计 ok",
        "角色边界",
        "分页边界",
        "撤销边界",
        "日志脱敏",
        "结论：**通过**",
    ):
        assert needle in text
