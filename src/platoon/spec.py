"""组织声明的读取与校验：YAML -> 不可变的 OrgSpec / RoleSpec。"""

from __future__ import annotations

import copy
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn

import yaml

from .errors import ERR_INVALID_ORG_SPEC, ERR_UNKNOWN_AGENT, TOOL_NAMES, PlatoonError
from .membership import MEMBER_ROLES, ROLE_OWNER
from .platforms import SHELLS, child_env
from .ratelimit import RateLimitSpec

_REQUIRED_ROLE_FIELDS = ("reports_to", "budget", "model")
_SUPERVISION_FIELDS = (
    "heartbeat_timeout_s",
    "max_rejections",
    "max_violations",
    "max_invalid_outputs",
)


@dataclass(frozen=True)
class RoleSpec:
    name: str
    reports_to: str | None
    subscribe: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    budget: int = 0
    model: str = "scripted"
    duty: str | None = None


@dataclass(frozen=True)
class MemberSpec:
    name: str
    role: str
    display_name: str | None = None


@dataclass(frozen=True)
class KnowledgeSpec:
    key: str
    owner: str
    value: Any


@dataclass(frozen=True)
class WorkspaceSpec:
    repo: Path
    test: str
    shell: str = "auto"


@dataclass(frozen=True)
class SupervisionSpec:
    heartbeat_timeout_s: float = 0.5
    max_rejections: int = 2
    max_violations: int = 2
    max_invalid_outputs: int = 2


@dataclass(frozen=True)
class OrgSpec:
    name: str
    roles: Mapping[str, RoleSpec]
    members: Mapping[str, MemberSpec] = field(default_factory=dict)
    knowledge: Mapping[str, KnowledgeSpec] = field(default_factory=dict)
    supervision: SupervisionSpec = field(default_factory=SupervisionSpec)
    rate_limit: RateLimitSpec = field(default_factory=RateLimitSpec)
    workspace: WorkspaceSpec | None = None

    def role(self, name: str) -> RoleSpec:
        try:
            return self.roles[name]
        except KeyError:
            raise PlatoonError(ERR_UNKNOWN_AGENT, reason=f"未定义角色 {name}") from None

    def top_level_roles(self) -> tuple[str, ...]:
        return tuple(name for name, role in self.roles.items() if role.reports_to is None)

    def subordinates(self, name: str) -> tuple[str, ...]:
        self.role(name)  # 未定义的角色直接报错，而不是返回空列表
        return tuple(role.name for role in self.roles.values() if role.reports_to == name)

    def to_dict(self) -> dict[str, Any]:
        roles: dict[str, Any] = {}
        for name, role in self.roles.items():
            item: dict[str, Any] = {
                "reports_to": role.reports_to,
                "subscribe": list(role.subscribe),
                "tools": list(role.tools),
                "budget": role.budget,
                "model": role.model,
            }
            if role.duty is not None:
                item["duty"] = role.duty
            roles[name] = item

        members = {
            name: {
                "role": member.role,
                **({"display_name": member.display_name} if member.display_name is not None else {}),
            }
            for name, member in self.members.items()
        }
        result: dict[str, Any] = {
            "org": self.name,
            "roles": roles,
            "knowledge": {
                key: {"owner": entry.owner, "value": copy.deepcopy(entry.value)}
                for key, entry in self.knowledge.items()
            },
            "supervision": {
                "heartbeat_timeout_s": self.supervision.heartbeat_timeout_s,
                "max_rejections": self.supervision.max_rejections,
                "max_violations": self.supervision.max_violations,
                "max_invalid_outputs": self.supervision.max_invalid_outputs,
            },
        }
        if self.rate_limit.enabled:
            result["rate_limit"] = {
                "max_requests": self.rate_limit.max_requests,
                "window_s": self.rate_limit.window_s,
            }
        if members:
            result["members"] = members
        if self.workspace is not None:
            result["workspace"] = {
                "repo": str(self.workspace.repo),
                "test": self.workspace.test,
            }
            if self.workspace.shell != "auto":
                result["workspace"]["shell"] = self.workspace.shell
        return result


def load_spec(path: Path) -> OrgSpec:
    """读取并校验一个组织声明文件。"""
    spec_path = Path(path)
    try:
        text = spec_path.read_text(encoding="utf-8")
    except OSError as exc:
        _invalid(str(spec_path), f"无法读取组织声明：{exc}")

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        _invalid(str(spec_path), f"YAML 解析失败：{exc}")

    if not isinstance(data, Mapping):
        _invalid(str(spec_path), "组织声明顶层必须是映射")

    data = dict(data)
    workspace = data.get("workspace")
    if isinstance(workspace, Mapping) and isinstance(workspace.get("repo"), str):
        repo = Path(workspace["repo"]).expanduser()
        if not repo.is_absolute():
            repo = spec_path.parent / repo
        data["workspace"] = {**workspace, "repo": str(repo)}
    return parse_spec(data)


def parse_spec(data: Mapping[str, Any]) -> OrgSpec:
    """把已解析的 YAML 数据转换成不可变规格。"""
    validate_spec(data)

    roles: dict[str, RoleSpec] = {}
    for name, raw in _roles(data).items():
        duty = raw.get("duty")
        roles[name] = RoleSpec(
            name=name,
            reports_to=raw["reports_to"],
            subscribe=tuple(raw.get("subscribe") or ()),
            tools=tuple(raw.get("tools") or ()),
            budget=int(raw["budget"]),
            model=raw["model"],
            duty=duty,
        )

    members = {
        name: MemberSpec(
            name=name,
            role=str(raw["role"]),
            display_name=raw.get("display_name"),
        )
        for name, raw in _members(data).items()
    }

    knowledge = {
        key: KnowledgeSpec(key=key, owner=raw["owner"], value=copy.deepcopy(raw["value"]))
        for key, raw in _knowledge(data).items()
    }

    raw_supervision = data.get("supervision")
    supervision = SupervisionSpec()
    if raw_supervision is not None:
        supervision = SupervisionSpec(
            heartbeat_timeout_s=float(
                raw_supervision.get("heartbeat_timeout_s", supervision.heartbeat_timeout_s)
            ),
            max_rejections=int(raw_supervision.get("max_rejections", supervision.max_rejections)),
            max_violations=int(raw_supervision.get("max_violations", supervision.max_violations)),
            max_invalid_outputs=int(
                raw_supervision.get("max_invalid_outputs", supervision.max_invalid_outputs)
            ),
        )

    rate_limit = RateLimitSpec()
    raw_rate_limit = data.get("rate_limit")
    if raw_rate_limit is not None:
        rate_limit = RateLimitSpec(
            max_requests=int(raw_rate_limit.get("max_requests", rate_limit.max_requests)),
            window_s=float(raw_rate_limit.get("window_s", rate_limit.window_s)),
        )

    workspace = None
    raw_workspace = data.get("workspace")
    if raw_workspace is not None:
        workspace = WorkspaceSpec(
            repo=Path(raw_workspace["repo"]),
            test=raw_workspace["test"],
            shell=str(raw_workspace.get("shell", "auto")).strip().lower() or "auto",
        )

    return OrgSpec(
        name=data["org"],
        roles=roles,
        members=members,
        knowledge=knowledge,
        supervision=supervision,
        rate_limit=rate_limit,
        workspace=workspace,
    )


def validate_spec(data: Mapping[str, Any]) -> None:
    """校验声明；非法时抛 ``PlatoonError(invalid_org_spec)``。"""
    if not isinstance(data, Mapping):
        _invalid(None, "组织声明顶层必须是映射")

    org = data.get("org")
    if not isinstance(org, str) or not org.strip():
        _invalid("org", "org 必须是非空字符串")

    roles = _roles(data)

    for name, raw in roles.items():
        location = f"roles.{name}"
        if not isinstance(name, str) or not name.strip():
            _invalid("roles", "角色名必须是非空字符串")
        if not isinstance(raw, Mapping):
            _invalid(location, "角色声明必须是映射")

        for field_name in _REQUIRED_ROLE_FIELDS:
            if field_name not in raw:
                _invalid(f"{location}.{field_name}", f"缺少必填字段 {field_name}")

        reports_to = raw["reports_to"]
        if reports_to is not None:
            if not isinstance(reports_to, str) or not reports_to.strip():
                _invalid(f"{location}.reports_to", "reports_to 必须是角色名或 null")
            if reports_to not in roles:
                _invalid(
                    f"{location}.reports_to",
                    f"引用了未定义的角色 {reports_to}",
                )

        budget = raw["budget"]
        if isinstance(budget, bool) or not isinstance(budget, int) or budget < 0:
            _invalid(f"{location}.budget", "budget 必须是非负整数")

        model = raw["model"]
        if not isinstance(model, str) or not model.strip():
            _invalid(f"{location}.model", "model 必须是非空字符串")

        _validate_string_list(raw.get("subscribe"), f"{location}.subscribe")
        tools = _validate_string_list(raw.get("tools"), f"{location}.tools")
        unknown_tools = [tool for tool in tools if tool not in TOOL_NAMES]
        if unknown_tools:
            _invalid(f"{location}.tools", f"未知工具：{', '.join(unknown_tools)}")

        duty = raw.get("duty")
        if duty is not None and not isinstance(duty, str):
            _invalid(f"{location}.duty", "duty 必须是字符串或 null")

    cycle = _find_reporting_cycle(roles)
    if cycle is not None:
        start = cycle[0]
        chain = " -> ".join([*cycle, start])
        _invalid(f"roles.{start}.reports_to", f"汇报关系成环：{chain}")

    members = _members(data)
    for name, raw in members.items():
        location = f"members.{name}"
        if (
            not isinstance(name, str)
            or not name.strip()
            or any(char.isspace() for char in name)
            or len(name) > 64
        ):
            _invalid("members", "成员名必须是非空、不含空白且不超过 64 个字符的字符串")
        if name in roles:
            _invalid(location, "成员名不能与角色名相同")
        if not isinstance(raw, Mapping):
            _invalid(location, "成员声明必须是映射")
        role = raw.get("role")
        if not isinstance(role, str) or role not in MEMBER_ROLES:
            allowed = ", ".join(sorted(MEMBER_ROLES))
            _invalid(f"{location}.role", f"role 必须是以下之一：{allowed}")
        display_name = raw.get("display_name")
        if display_name is not None and not isinstance(display_name, str):
            _invalid(f"{location}.display_name", "display_name 必须是字符串或 null")
    if members and not any(raw.get("role") == ROLE_OWNER for raw in members.values()):
        _invalid("members", "至少需要一个 owner")

    for key, raw in _knowledge(data).items():
        location = f"knowledge.{key}"
        if not isinstance(key, str) or not key.strip():
            _invalid("knowledge", "共享知识的键必须是非空字符串")
        if not isinstance(raw, Mapping):
            _invalid(location, "共享知识条目必须是映射")
        if "owner" not in raw:
            _invalid(f"{location}.owner", "缺少必填字段 owner")
        if "value" not in raw:
            _invalid(f"{location}.value", "缺少必填字段 value")
        owner = raw["owner"]
        if not isinstance(owner, str) or owner not in roles:
            _invalid(f"{location}.owner", f"引用了未定义的角色 {owner}")

    raw_supervision = data.get("supervision")
    if raw_supervision is not None:
        if not isinstance(raw_supervision, Mapping):
            _invalid("supervision", "supervision 必须是映射")
        for field_name in _SUPERVISION_FIELDS:
            if field_name not in raw_supervision:
                continue
            value = raw_supervision[field_name]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                _invalid(f"supervision.{field_name}", f"{field_name} 必须是正数")

    raw_rate_limit = data.get("rate_limit")
    if raw_rate_limit is not None:
        if not isinstance(raw_rate_limit, Mapping):
            _invalid("rate_limit", "rate_limit 必须是映射")
        max_requests = raw_rate_limit.get("max_requests")
        if max_requests is not None and (
            isinstance(max_requests, bool) or not isinstance(max_requests, int) or max_requests < 0
        ):
            _invalid("rate_limit.max_requests", "max_requests 必须是非负整数")
        window_s = raw_rate_limit.get("window_s")
        if window_s is not None and (
            isinstance(window_s, bool) or not isinstance(window_s, (int, float)) or window_s <= 0
        ):
            _invalid("rate_limit.window_s", "window_s 必须是正数")

    raw_workspace = data.get("workspace")
    if raw_workspace is not None:
        if not isinstance(raw_workspace, Mapping):
            _invalid("workspace", "workspace 必须是映射")
        repo = raw_workspace.get("repo")
        if not isinstance(repo, str) or not repo.strip():
            _invalid("workspace.repo", "repo 必须是非空字符串")
        test = raw_workspace.get("test")
        if not isinstance(test, str) or not test.strip():
            _invalid("workspace.test", "test 必须是非空字符串")
        shell = raw_workspace.get("shell", "auto")
        if not isinstance(shell, str) or shell.strip().lower() not in SHELLS:
            allowed = ", ".join(sorted(SHELLS))
            _invalid("workspace.shell", f"shell 必须是以下之一：{allowed}")
        _validate_git_repo(Path(repo), "workspace.repo")


# ---- 内部辅助 -----------------------------------------------------------


def _invalid(location: str | None, reason: str) -> NoReturn:
    raise PlatoonError(ERR_INVALID_ORG_SPEC, location=location, reason=reason)


def _roles(data: Mapping[str, Any]) -> Mapping[str, Any]:
    roles = data.get("roles")
    if not isinstance(roles, Mapping):
        _invalid("roles", "roles 必须是非空映射")
    if not roles:
        _invalid("roles", "roles 不能为空")
    return roles


def _members(data: Mapping[str, Any]) -> Mapping[str, Any]:
    members = data.get("members")
    if members is None:
        return {}
    if not isinstance(members, Mapping):
        _invalid("members", "members 必须是映射")
    if not members:
        _invalid("members", "members 不能为空映射")
    return members


def _knowledge(data: Mapping[str, Any]) -> Mapping[str, Any]:
    knowledge = data.get("knowledge")
    if knowledge is None:
        return {}
    if not isinstance(knowledge, Mapping):
        _invalid("knowledge", "knowledge 必须是映射")
    return knowledge


def _validate_string_list(value: Any, location: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        _invalid(location, "必须是字符串列表")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            _invalid(location, "必须是字符串列表")
        result.append(item)
    return tuple(result)


def _find_reporting_cycle(roles: Mapping[str, Any]) -> list[str] | None:
    for start in roles:
        path: list[str] = []
        index: dict[str, int] = {}
        current: str | None = start
        while current is not None:
            if current in index:
                return path[index[current] :]
            index[current] = len(path)
            path.append(current)
            raw = roles.get(current)
            if not isinstance(raw, Mapping):
                break
            current = raw.get("reports_to")
        # 未定义角色在单角色校验时已经报错；这里防御性地结束遍历。
    return None


def _validate_git_repo(repo: Path, location: str) -> None:
    if not repo.is_dir():
        _invalid(location, f"仓库不存在或不是目录：{repo}")
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--verify", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=child_env(),
            check=False,
        )
    except OSError as exc:
        _invalid(location, f"无法检查 git 仓库：{exc}")
    if result.returncode != 0:
        _invalid(location, f"仓库必须是已有至少一个提交的 git 仓库：{repo}")
