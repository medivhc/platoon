"""P49 成员流端到端验收脚本：邀请 → 接受 → 角色变更 → 分页筛选 → 审计查询。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "members_flow_e2e.py"


@pytest.mark.feature("F-MEMBER-003")
def test_members_flow_e2e_covers_invite_accept_role_paging_and_audit(tmp_path: Path) -> None:
    report = tmp_path / "acceptance-latest.md"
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
    assert set(phases) == {"prepare", "serve", "invite", "accept", "role", "paging", "audit", "stop"}
    assert all(phase["ok"] for phase in phases.values()), phases

    evidence = summary["evidence"]
    assert evidence["invite"]["pending_total"] == 2
    assert evidence["accept"]["form_status"] == 303
    assert evidence["accept"]["member"] == {"name": "dave", "role": "member", "invited_by": "bob"}

    assert evidence["role"]["promoted"] == {"target": "dave", "role": "admin"}
    assert evidence["role"]["denied"]["error"] == "permission_denied"
    assert evidence["role"]["denied"]["actor"] == "bob"

    assert evidence["paging"]["cli_role_items"] == ["bob", "dave"]
    assert evidence["paging"]["cli_next_offset"] == 2
    assert evidence["paging"]["cli_last_page"] == ["erin", "frank"]
    assert evidence["paging"]["http_next_offset"] == 1
    assert evidence["paging"]["invalid_limit_status"] == 400

    assert evidence["audit"]["ok"] == {
        "target": "dave",
        "detail": {"from": "member", "to": "admin"},
    }
    assert evidence["audit"]["denied"]["requested_role"] == "owner"

    text = report.read_text(encoding="utf-8")
    for needle in (
        "成员流端到端验收：邀请 → 接受 → 角色变更 → 分页筛选 → 审计查询",
        "浏览器打开接受页并以表单接受邀请",
        "角色审计 ok",
        "结论：**通过**",
    ):
        assert needle in text
