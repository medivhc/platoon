"""组织多成员、角色权限、邀请/移除与审计日志（P4）。"""

from __future__ import annotations

import pytest

from tests.e2e.harness import expect_error, turn

pytestmark = pytest.mark.mvp

MEMBERS = ("alice", "bob", "carol")


def _with_members(spec):
    spec.member("alice", role="owner", display_name="Alice")
    spec.member("bob", role="admin")
    spec.member("carol", role="member")
    return spec


@pytest.mark.feature("F-MEMBER-001")
def test_F_MEMBER_001_a_members_are_visible_and_first_owner_is_default(launch, spec):
    org = launch(_with_members(spec))
    members = org.members()
    assert set(members) == set(MEMBERS)
    assert members["alice"]["role"] == "owner"
    assert members["alice"]["display_name"] == "Alice"
    assert members["bob"]["role"] == "admin"
    assert members["carol"]["role"] == "member"
    assert org.whoami()["name"] == "alice"


@pytest.mark.feature("F-MEMBER-001")
def test_F_MEMBER_001_b_tasks_record_the_submitting_member(launch, spec):
    org = launch(_with_members(spec))
    own = org.submit("写代码", "能跑", to="pm", actor="carol")
    assert org.task(own)["issuer"] == "carol"
    default = org.submit("写测试", "能跑", to="pm")
    assert org.task(default)["issuer"] == "alice"
    expect_error(
        lambda: org.submit("越权", "不应该发生", to="pm", actor="nobody"),
        "member_not_found",
    )


@pytest.mark.feature("F-MEMBER-001")
def test_F_MEMBER_001_d_member_tasks_complete_without_an_agent_acceptance(launch, spec, model):
    """成员是人类发起方，成功交付后直接 succeeded，不会停在无人验收的 delivered。"""
    model.script("pm", turn("deliver", status="success", artifact="member-1"))
    org = launch(_with_members(spec))
    own = org.submit("写代码", "能跑", to="pm", actor="carol")
    done = org.wait_task(own, "succeeded")
    assert done["issuer"] == "carol"
    assert done["result"] == {"artifact": "member-1"}


@pytest.mark.feature("F-MEMBER-001")
def test_F_MEMBER_001_c_legacy_org_without_members_gets_human_owner(launch, spec):
    org = launch(spec)
    members = org.members()
    assert list(members) == ["human"]
    assert members["human"]["role"] == "owner"
    assert org.whoami()["name"] == "human"

    task = org.submit("旧组织任务", "能跑", to="pm")
    assert org.task(task)["issuer"] == "human"


@pytest.mark.feature("F-MEMBER-002")
def test_F_MEMBER_002_a_permission_matrix_is_enforced(launch, spec):
    org = launch(_with_members(spec))
    matrix = org.permission_matrix(actor="alice")
    assert "member.role" not in matrix["roles"]["admin"]
    assert "audit.read" not in matrix["roles"]["member"]
    assert matrix["own_only"] == ["task.cancel"]

    expect_error(lambda: org.invite_member("dave", actor="carol"), "permission_denied")
    expect_error(
        lambda: org.set_member_role("carol", "admin", actor="bob"),
        "permission_denied",
    )
    expect_error(lambda: org.audit_log(actor="carol"), "permission_denied")
    assert org.invite_member("dave", actor="bob")["status"] == "pending"


@pytest.mark.feature("F-MEMBER-002")
def test_F_MEMBER_002_b_member_can_cancel_own_task_only(launch, spec):
    org = launch(_with_members(spec))
    others = org.submit("别人的任务", "能跑", to="pm", actor="alice")
    expect_error(lambda: org.cancel(others, actor="carol"), "permission_denied")
    assert org.task(others)["state"] != "cancelled"

    own = org.submit("自己的任务", "能跑", to="pm", actor="carol")
    org.cancel(own, actor="carol")
    org.wait_task(own, "cancelled")


@pytest.mark.feature("F-MEMBER-003")
def test_F_MEMBER_003_a_invitation_accept_and_duplicate_guards(launch, spec):
    org = launch(_with_members(spec))
    invitation = org.invite_member("dave", actor="bob")
    assert invitation["token"].startswith("inv_")
    assert invitation["invited_by"] == "bob"
    assert [item["name"] for item in org.invitations(actor="alice", status="pending")] == ["dave"]

    member = org.accept_invitation(invitation["token"])
    assert member["name"] == "dave"
    assert member["invited_by"] == "bob"
    assert org.member("dave", actor="carol")["role"] == "member"

    expect_error(lambda: org.invite_member("dave", actor="alice"), "member_exists")
    expect_error(
        lambda: org.accept_invitation(invitation["token"]),
        "invitation_not_pending",
    )


@pytest.mark.feature("F-MEMBER-003")
def test_F_MEMBER_003_b_only_owner_can_invite_owner_and_revoke_works(launch, spec):
    org = launch(_with_members(spec))
    expect_error(
        lambda: org.invite_member("dave", "owner", actor="bob"),
        "permission_denied",
    )
    owner_invite = org.invite_member("dave", "owner", actor="alice")
    revoked = org.revoke_invitation(owner_invite["token"], actor="bob")
    assert revoked["status"] == "revoked"
    expect_error(
        lambda: org.accept_invitation(owner_invite["token"]),
        "invitation_not_pending",
    )


@pytest.mark.feature("F-MEMBER-003")
def test_F_MEMBER_003_c_accept_requires_the_invited_identity_and_is_audited(launch, spec):
    org = launch(_with_members(spec))
    invitation = org.invite_member("dave", actor="bob")

    expect_error(
        lambda: org.accept_invitation(invitation["token"], actor="carol"),
        "permission_denied",
    )
    assert [item["name"] for item in org.invitations(actor="alice", status="pending")] == ["dave"]
    denied = org.audit_log(actor="alice", action="member.accept", outcome="denied")
    assert len(denied) == 1
    assert denied[0]["actor"] == "carol"
    assert denied[0]["target"] == "dave"

    accepted = org.accept_invitation(invitation["token"], actor="dave")
    assert accepted["name"] == "dave"


@pytest.mark.feature("F-MEMBER-004")
def test_F_MEMBER_004_a_remove_member_and_protect_last_owner(launch, spec):
    org = launch(_with_members(spec))
    expect_error(lambda: org.remove_member("alice", actor="bob"), "permission_denied")
    expect_error(lambda: org.remove_member("alice", actor="alice"), "last_owner")
    assert org.remove_member("carol", actor="bob")["role"] == "member"
    expect_error(lambda: org.member("carol", actor="alice"), "member_not_found")


@pytest.mark.feature("F-MEMBER-004")
def test_F_MEMBER_004_b_role_change_can_transfer_ownership(launch, spec):
    org = launch(_with_members(spec))
    expect_error(
        lambda: org.set_member_role("bob", "owner", actor="bob"),
        "permission_denied",
    )
    assert org.set_member_role("bob", "owner", actor="alice")["role"] == "owner"
    assert org.set_member_role("alice", "admin", actor="bob")["role"] == "admin"
    expect_error(lambda: org.set_member_role("bob", "member", actor="bob"), "last_owner")
    assert org.whoami(actor="bob")["role"] == "owner"


@pytest.mark.feature("F-MEMBER-004")
def test_F_MEMBER_004_c_removed_member_cannot_submit_but_history_is_kept(launch, spec):
    org = launch(_with_members(spec))
    task = org.submit("写代码", "能跑", to="pm", actor="carol")
    org.remove_member("carol", actor="bob")

    expect_error(
        lambda: org.submit("越权", "不应该发生", to="pm", actor="carol"),
        "member_not_found",
    )
    assert org.task(task)["issuer"] == "carol"
    assert any(
        entry["action"] == "task.submit" and entry["actor"] == "carol"
        for entry in org.audit_log(actor="alice", actor_filter="carol")
    )


@pytest.mark.feature("F-MEMBER-005")
def test_F_MEMBER_005_a_audit_log_records_membership_and_task_actions(launch, spec):
    org = launch(_with_members(spec))
    org.submit("写代码", "能跑", to="pm", actor="carol")
    org.invite_member("dave", actor="bob")
    expect_error(lambda: org.invite_member("eve", actor="carol"), "permission_denied")

    entries = org.audit_log(actor="alice")
    assert next(entry["action"] for entry in entries) == "org.launch"
    assert {"task.submit", "member.invite"} <= {entry["action"] for entry in entries}
    denied = org.audit_log(actor="alice", action="member.invite", outcome="denied")
    assert len(denied) == 1
    assert denied[0]["actor"] == "carol"

    by_member = org.audit_log(actor="alice", actor_filter="bob")
    assert by_member
    assert {entry["actor"] for entry in by_member} == {"bob"}
    latest = org.audit_log(actor="alice", limit=1)
    assert latest == [entries[-1]]


@pytest.mark.feature("F-MEMBER-005")
def test_F_MEMBER_005_c_audit_supports_target_outcome_and_since_filters(launch, spec):
    org = launch(_with_members(spec))
    org.invite_member("dave", actor="bob")
    expect_error(lambda: org.invite_member("eve", actor="carol"), "permission_denied")

    by_target = org.audit_log(actor="alice", target="dave")
    assert {entry["action"] for entry in by_target} == {"member.invite"}
    assert {entry["target"] for entry in by_target} == {"dave"}

    denied = org.audit_log(actor="alice", outcome="denied")
    assert len(denied) == 1
    assert denied[0]["target"] == "eve"

    assert org.audit_log(actor="alice", since="2999-01-01T00:00:00+00:00") == []
    expect_error(
        lambda: org.audit_log(actor="alice", since="not-a-timestamp"),
        "invalid_request",
    )
    expect_error(lambda: org.audit_log(actor="alice", limit=0), "invalid_request")


@pytest.mark.feature("F-MEMBER-005")
def test_F_MEMBER_005_b_membership_and_audit_survive_relaunch(launch, spec):
    first = launch(_with_members(spec))
    invitation = first.invite_member("dave", actor="bob")
    first.accept_invitation(invitation["token"])

    second = launch(_with_members(spec))
    assert second.member("dave", actor="alice")["invited_by"] == "bob"
    actions = [entry["action"] for entry in second.audit_log(actor="alice")]
    assert actions.count("member.invite") == 1
    assert actions.count("member.accept") == 1
