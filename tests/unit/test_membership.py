"""成员、角色权限、邀请与审计的单元测试（P4）。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from platoon.errors import (
    ERR_INVALID_MEMBERSHIP,
    ERR_INVALID_ORG_SPEC,
    ERR_INVITATION_EXISTS,
    ERR_INVITATION_EXPIRED,
    ERR_INVITATION_NOT_FOUND,
    ERR_INVITATION_NOT_PENDING,
    ERR_LAST_OWNER,
    ERR_MEMBER_EXISTS,
    ERR_MEMBER_NOT_FOUND,
    ERR_PERMISSION_DENIED,
    PlatoonError,
)
from platoon.membership import (
    ACTION_CANCEL_TASK,
    ACTION_INVITE_MEMBER,
    ACTION_LIST_INVITATIONS,
    ACTION_READ_AUDIT,
    ACTION_SET_MEMBER_ROLE,
    MemberRegistry,
)
from platoon.spec import parse_spec

SEED = {
    "alice": {"role": "owner", "display_name": "Alice"},
    "bob": {"role": "admin"},
    "carol": {"role": "member"},
}


def _registry(**kwargs) -> MemberRegistry:
    return MemberRegistry(SEED, **kwargs)


def _code(fn, expected: str) -> PlatoonError:
    with pytest.raises(PlatoonError) as caught:
        fn()
    assert caught.value.code == expected
    return caught.value


def test_default_seed_is_human_owner() -> None:
    registry = MemberRegistry()
    assert registry.default_actor == "human"
    assert registry.role_of("human") == "owner"
    assert registry.members()["human"]["role"] == "owner"
    assert ACTION_READ_AUDIT in registry.permission_matrix()["roles"]["owner"]


def test_explicit_seed_and_permission_matrix() -> None:
    registry = _registry()
    assert registry.default_actor == "alice"
    assert set(registry.members()) == {"alice", "bob", "carol"}
    matrix = registry.permission_matrix()
    assert ACTION_SET_MEMBER_ROLE not in matrix["roles"]["admin"]
    assert ACTION_READ_AUDIT not in matrix["roles"]["member"]
    assert ACTION_LIST_INVITATIONS in matrix["roles"]["admin"]
    assert matrix["own_only"] == [ACTION_CANCEL_TASK]


def test_member_cannot_invite_and_denial_is_audited() -> None:
    registry = _registry()
    _code(lambda: registry.invite("dave", actor="carol"), ERR_PERMISSION_DENIED)
    denied = registry.audit_log(actor="alice", action=ACTION_INVITE_MEMBER, outcome="denied")
    assert len(denied) == 1
    assert denied[0]["actor"] == "carol"
    assert denied[0]["detail"]["role"] == "member"


def test_admin_invites_member_and_accept_flow() -> None:
    registry = _registry()
    invitation = registry.invite("dave", actor="bob")
    assert invitation["status"] == "pending"
    assert invitation["token"].startswith("inv_")
    _code(lambda: registry.invite("dave", actor="alice"), ERR_INVITATION_EXISTS)

    member = registry.accept_invitation(invitation["token"])
    assert member["name"] == "dave"
    assert member["invited_by"] == "bob"
    assert registry.role_of("dave") == "member"
    _code(
        lambda: registry.accept_invitation(invitation["token"]),
        ERR_INVITATION_NOT_PENDING,
    )


def test_admin_cannot_invite_owner_but_owner_can() -> None:
    registry = _registry()
    _code(lambda: registry.invite("dave", "owner", actor="bob"), ERR_PERMISSION_DENIED)
    invitation = registry.invite("dave", "owner", actor="alice")
    assert invitation["role"] == "owner"
    registry.accept_invitation(invitation["token"])
    assert registry.role_of("dave") == "owner"


def test_revoke_invitation() -> None:
    registry = _registry()
    invitation = registry.invite("dave", actor="bob")
    _code(
        lambda: registry.revoke_invitation(invitation["token"], actor="carol"),
        ERR_PERMISSION_DENIED,
    )
    revoked = registry.revoke_invitation(invitation["token"], actor="bob")
    assert revoked["status"] == "revoked"
    assert revoked["revoked_by"] == "bob"
    _code(
        lambda: registry.accept_invitation(invitation["token"]),
        ERR_INVITATION_NOT_PENDING,
    )
    _code(
        lambda: registry.revoke_invitation("inv_missing", actor="bob"),
        ERR_INVITATION_NOT_FOUND,
    )


def test_expired_invitation_is_rejected() -> None:
    now = ["2026-01-01T00:00:00+00:00"]

    def clock() -> str:
        return now[0]

    registry = _registry(now=clock)
    invitation = registry.invite("dave", actor="alice", ttl_seconds=10)
    now[0] = "2026-01-01T00:00:11+00:00"
    _code(
        lambda: registry.accept_invitation(invitation["token"]),
        ERR_INVITATION_EXPIRED,
    )
    invitations = registry.list_invitations(actor="alice", status="expired")
    assert [item["token"] for item in invitations] == [invitation["token"]]


def test_remove_member_and_last_owner_protection() -> None:
    registry = _registry()
    removed = registry.remove("carol", actor="alice")
    assert removed["role"] == "member"
    _code(lambda: registry.member("carol", actor="alice"), ERR_MEMBER_NOT_FOUND)

    _code(lambda: registry.remove("alice", actor="bob"), ERR_PERMISSION_DENIED)
    _code(lambda: registry.remove("alice", actor="alice"), ERR_LAST_OWNER)

    registry.set_role("bob", "owner", actor="alice")
    assert registry.remove("alice", actor="alice")["role"] == "owner"
    assert registry.default_actor == "bob"


def test_set_role_owner_only_and_last_owner_protection() -> None:
    registry = _registry()
    _code(
        lambda: registry.set_role("carol", "admin", actor="bob"),
        ERR_PERMISSION_DENIED,
    )
    promoted = registry.set_role("bob", "owner", actor="alice")
    assert promoted["role"] == "owner"
    registry.set_role("alice", "admin", actor="bob")
    _code(
        lambda: registry.set_role("bob", "member", actor="bob"),
        ERR_LAST_OWNER,
    )
    assert registry.role_of("alice") == "admin"
    assert registry.role_of("bob") == "owner"


def test_member_can_cancel_own_task_only() -> None:
    registry = _registry()
    assert registry.require("carol", ACTION_CANCEL_TASK, owner="carol") == "carol"
    _code(
        lambda: registry.require("carol", ACTION_CANCEL_TASK, owner="bob"),
        ERR_PERMISSION_DENIED,
    )
    assert registry.require("bob", ACTION_CANCEL_TASK, owner="carol") == "bob"


def test_audit_filters_and_limit() -> None:
    registry = _registry()
    invitation = registry.invite("dave", actor="bob")
    registry.accept_invitation(invitation["token"])
    registry.record("bob", "task.submit", "t1", detail={"to": "pm"})
    registry.record("bob", "task.submit", "t2", detail={"to": "pm"})

    by_action = registry.audit_log(actor="alice", action="task.submit")
    assert [entry["target"] for entry in by_action] == ["t1", "t2"]
    by_actor = registry.audit_log(actor="alice", actor_filter="bob")
    assert [entry["target"] for entry in by_actor] == ["dave", "t1", "t2"]
    by_outcome = registry.audit_log(actor="alice", outcome="denied")
    assert by_outcome == []
    latest = registry.audit_log(actor="alice", limit=1)
    assert latest[0]["target"] == "t2"
    _code(lambda: registry.audit_log(actor="carol"), ERR_PERMISSION_DENIED)


def test_membership_state_persists_and_reloads(tmp_path: Path) -> None:
    store = tmp_path / "members.json"
    first = _registry(store=store)
    invitation = first.invite("dave", actor="bob")
    first.accept_invitation(invitation["token"])

    second = _registry(store=store)
    assert second.role_of("dave") == "member"
    assert second.audit_log(actor="alice")
    assert not list(tmp_path.glob(".members.json.*.tmp"))

    second.invite("erin", actor="alice")
    assert "erin" not in second.members()
    assert "erin" in {item["name"] for item in first.list_invitations(actor="alice")}


def test_invalid_store_is_rejected(tmp_path: Path) -> None:
    store = tmp_path / "members.json"
    store.write_text(json.dumps({"version": 1, "members": {}}), encoding="utf-8")
    with pytest.raises(PlatoonError) as caught:
        _registry(store=store)
    assert caught.value.code == ERR_INVALID_MEMBERSHIP


def test_member_exists_and_unknown_member_errors() -> None:
    registry = _registry()
    _code(lambda: registry.invite("alice", actor="alice"), ERR_MEMBER_EXISTS)
    _code(lambda: registry.members(actor="nobody"), ERR_MEMBER_NOT_FOUND)
    with pytest.raises(PlatoonError) as caught:
        registry.accept_invitation("inv_missing")
    assert caught.value.code == ERR_INVITATION_NOT_FOUND


def _base_spec() -> dict:
    return {
        "org": "spec-members",
        "roles": {
            "pm": {"reports_to": None, "budget": 1, "model": "scripted"},
        },
    }


def test_spec_requires_at_least_one_owner() -> None:
    data = copy.deepcopy(_base_spec())
    data["members"] = {"bob": {"role": "admin"}}
    with pytest.raises(PlatoonError) as caught:
        parse_spec(data)
    assert caught.value.code == ERR_INVALID_ORG_SPEC
    assert caught.value.location == "members"


def test_spec_rejects_member_name_colliding_with_role() -> None:
    data = copy.deepcopy(_base_spec())
    data["members"] = {"pm": {"role": "owner"}}
    with pytest.raises(PlatoonError) as caught:
        parse_spec(data)
    assert caught.value.location == "members.pm"


def test_spec_accepts_members_and_round_trips() -> None:
    data = copy.deepcopy(_base_spec())
    data["members"] = {
        "alice": {"role": "owner", "display_name": "Alice"},
        "bob": {"role": "member"},
    }
    spec = parse_spec(data)
    assert spec.members["alice"].role == "owner"
    assert spec.to_dict()["members"] == data["members"]
