"""成员、角色权限、邀请与审计的单元测试（P4）。"""

from __future__ import annotations

import copy
import json
import threading
from pathlib import Path
from typing import Any

import pytest

from platoon.errors import (
    ERR_INVALID_MEMBERSHIP,
    ERR_INVALID_ORG_SPEC,
    ERR_INVALID_REQUEST,
    ERR_INVALID_ROLE,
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


def test_members_page_filters_and_paginates() -> None:
    registry = _registry()
    page = registry.members_page(actor="alice", role="member", limit=2, offset=0)
    assert page["total"] == 1
    assert [item["name"] for item in page["items"]] == ["carol"]
    assert page["next_offset"] is None

    all_members = registry.members_page(actor="alice", limit=2, offset=1)
    assert all_members["total"] == 3
    assert [item["name"] for item in all_members["items"]] == ["bob", "carol"]
    assert all_members["next_offset"] is None

    by_query = registry.members_page(actor="alice", query="ALI")
    assert [item["name"] for item in by_query["items"]] == ["alice"]

    _code(lambda: registry.members_page(actor="alice", role="root"), ERR_INVALID_REQUEST)
    _code(lambda: registry.members_page(actor="alice", limit=0), ERR_INVALID_REQUEST)
    _code(lambda: registry.members_page(actor="alice", offset=-1), ERR_INVALID_REQUEST)


def test_invitation_lookup_reports_effective_status_and_accept_path() -> None:
    now = ["2026-01-01T00:00:00+00:00"]

    def clock() -> str:
        return now[0]

    registry = _registry(now=clock)
    invitation = registry.invite("dave", actor="bob", ttl_seconds=10)
    pending = registry.invitation(invitation["token"])
    assert pending["status"] == "pending"
    assert pending["accept_path"] == f"/invitations/{invitation['token']}"

    now[0] = "2026-01-01T00:00:11+00:00"
    expired = registry.invitation(invitation["token"])
    assert expired["status"] == "expired"
    _code(lambda: registry.invitation("inv_missing"), ERR_INVITATION_NOT_FOUND)


def test_invalid_role_is_rejected_and_audited() -> None:
    registry = _registry()
    _code(lambda: registry.set_role("carol", "root", actor="alice"), ERR_INVALID_ROLE)
    rejected = registry.audit_log(actor="alice", action=ACTION_SET_MEMBER_ROLE, outcome="rejected")
    assert rejected[-1]["target"] == "carol"
    assert rejected[-1]["detail"] == {"requested_role": "root", "from": "member"}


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


def test_expired_invitation_is_reported_by_listing_before_accept() -> None:
    now = ["2026-01-01T00:00:00+00:00"]

    def clock() -> str:
        return now[0]

    registry = _registry(now=clock)
    invitation = registry.invite("dave", actor="alice", ttl_seconds=10)
    assert [item["token"] for item in registry.list_invitations(actor="alice", status="pending")] == [
        invitation["token"]
    ]

    now[0] = "2026-01-01T00:00:11+00:00"
    expired = registry.list_invitations(actor="alice", status="expired")
    assert [item["token"] for item in expired] == [invitation["token"]]
    assert expired[0]["status"] == "expired"
    assert registry.list_invitations(actor="alice", status="pending") == []

    # 查询只反映状态，不替代 accept 的稳定错误码；接受后状态才落盘为 expired。
    _code(
        lambda: registry.accept_invitation(invitation["token"]),
        ERR_INVITATION_EXPIRED,
    )
    assert [item["token"] for item in registry.list_invitations(actor="alice", status="expired")] == [
        invitation["token"]
    ]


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


def test_audit_is_appended_to_sidecar_log_without_growing_snapshot(tmp_path: Path) -> None:
    store = tmp_path / "members.json"
    registry = _registry(store=store)
    for index in range(20):
        registry.record("bob", "task.submit", f"t{index}")
    snapshot_size = store.stat().st_size

    for index in range(20, 200):
        registry.record("bob", "task.submit", f"t{index}")

    audit_path = tmp_path / "members.audit.jsonl"
    assert audit_path.exists()
    entries = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines() if line]
    assert len(entries) == 200
    assert [entry["seq"] for entry in entries] == list(range(1, 201))
    assert store.stat().st_size == snapshot_size
    assert json.loads(store.read_text(encoding="utf-8"))["audit"] == []


def test_audit_sidecar_is_visible_across_registries(tmp_path: Path) -> None:
    store = tmp_path / "members.json"
    first = _registry(store=store)
    second = _registry(store=store)

    first.record("bob", "task.submit", "t1")
    assert [entry["target"] for entry in second.audit_log(actor="alice", action="task.submit")] == ["t1"]

    second.record("bob", "task.submit", "t2")
    entries = first.audit_log(actor="alice", action="task.submit")
    assert [entry["target"] for entry in entries] == ["t1", "t2"]
    assert [entry["seq"] for entry in entries] == [1, 2]


def test_unchanged_audit_sidecar_is_not_reread(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = tmp_path / "members.json"
    registry = _registry(store=store)
    calls = 0
    original = registry._read_audit_file_locked

    def counting(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(registry, "_read_audit_file_locked", counting)
    for index in range(10):
        registry.record("bob", "task.submit", f"t{index}")
    assert calls == 0


def test_concurrent_audit_appends_keep_sequence(tmp_path: Path) -> None:
    store = tmp_path / "members.json"
    registries = [_registry(store=store) for _ in range(4)]
    errors: list[BaseException] = []

    def worker(registry: MemberRegistry, prefix: str) -> None:
        try:
            for index in range(25):
                registry.record("bob", "task.submit", f"{prefix}-{index}")
        except BaseException as exc:  # pragma: no cover - 只在并发缺陷时触发
            errors.append(exc)

    threads = [
        threading.Thread(target=worker, args=(registry, f"w{index}"))
        for index, registry in enumerate(registries)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    audit_path = tmp_path / "members.audit.jsonl"
    entries = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines() if line]
    assert [entry["seq"] for entry in entries] == list(range(1, 101))
    assert len({entry["target"] for entry in entries}) == 100


def test_legacy_audit_snapshot_is_migrated_to_sidecar(tmp_path: Path) -> None:
    store = tmp_path / "members.json"
    members = {
        name: {"name": name, "role": raw["role"], "display_name": raw.get("display_name")}
        for name, raw in SEED.items()
    }
    store.write_text(
        json.dumps(
            {
                "version": 1,
                "members": members,
                "invitations": [],
                "audit": [
                    {
                        "seq": 1,
                        "at": "2026-01-01T00:00:00+00:00",
                        "actor": "alice",
                        "action": "org.launch",
                        "target": "legacy",
                        "outcome": "ok",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    registry = _registry(store=store)
    assert [entry["seq"] for entry in registry.audit_log(actor="alice")] == [1]
    registry.record("bob", "task.submit", "t2")

    audit_path = tmp_path / "members.audit.jsonl"
    entries = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines() if line]
    assert [entry["seq"] for entry in entries] == [1, 2]
    assert [entry["target"] for entry in entries] == ["legacy", "t2"]


def test_legacy_audit_merges_with_existing_sidecar(tmp_path: Path) -> None:
    store = tmp_path / "members.json"
    members = {
        name: {"name": name, "role": raw["role"], "display_name": raw.get("display_name")}
        for name, raw in SEED.items()
    }
    store.write_text(
        json.dumps(
            {
                "version": 1,
                "members": members,
                "invitations": [],
                "audit": [
                    {
                        "seq": 1,
                        "at": "2026-01-01T00:00:00+00:00",
                        "actor": "alice",
                        "action": "org.launch",
                        "target": "legacy",
                        "outcome": "ok",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    audit_path = tmp_path / "members.audit.jsonl"
    audit_path.write_text(
        json.dumps(
            {
                "seq": 2,
                "at": "2026-01-01T00:00:01+00:00",
                "actor": "bob",
                "action": "task.submit",
                "target": "sidecar",
                "outcome": "ok",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    registry = _registry(store=store)
    assert [entry["seq"] for entry in registry.audit_log(actor="alice")] == [1, 2]
    registry.record("bob", "task.submit", "t3")
    entries = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines() if line]
    assert [entry["seq"] for entry in entries] == [1, 2, 3]


def test_corrupt_audit_sidecar_is_rejected(tmp_path: Path) -> None:
    store = tmp_path / "members.json"
    first = _registry(store=store)
    first.record("bob", "task.submit", "t1")
    (tmp_path / "members.audit.jsonl").write_text("{not-json}\n", encoding="utf-8")

    with pytest.raises(PlatoonError) as caught:
        _registry(store=store)
    assert caught.value.code == ERR_INVALID_MEMBERSHIP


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
