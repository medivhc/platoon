"""组织声明的读取与校验：YAML -> 不可变的 OrgSpec / RoleSpec。"""

from __future__ import annotations

import copy
import math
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
# 保留的模型名：由传入的脚本模型驱动，不能被档位名占用（F-AGENT-002）。
SCRIPTED_MODEL = "scripted"
_SUPERVISION_FIELDS = (
    "heartbeat_timeout_s",
    "max_rejections",
    "max_violations",
    "max_invalid_outputs",
    "collab_timeout_s",
)


@dataclass(frozen=True)
class ModelTierSpec:
    """具名模型档位（F-AGENT-002）：档位名 -> 实际模型名。"""

    name: str
    model: str


@dataclass(frozen=True)
class RoleSpec:
    name: str
    reports_to: str | None
    subscribe: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    budget: int = 0
    model: str = "scripted"
    duty: str | None = None
    # 单角色空闲休眠覆盖（F-LIFE-002）；None 表示沿用顶层 lifecycle 配置。
    idle_timeout_s: float | None = None
    # 可选能力标签（F-COLLAB-002）；按能力找人时用于匹配候选。
    capabilities: tuple[str, ...] = ()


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
class EngineSpec:
    """外部执行引擎（F-AGENT-010）；当前支持 agent-runtime。"""

    type: str = "agent-runtime"
    url: str = "http://127.0.0.1:7419"
    provider: str = "openai"
    token_env: str = "AGENT_RUNTIME_TOKEN"
    workspace: Path | None = None
    trace_dir: Path | None = None
    timeout_s: float = 120.0


@dataclass(frozen=True)
class SupervisionSpec:
    heartbeat_timeout_s: float = 0.5
    max_rejections: int = 2
    max_violations: int = 2
    max_invalid_outputs: int = 2
    collab_timeout_s: float = 30.0


@dataclass(frozen=True)
class LifecycleSpec:
    """空闲休眠配置（F-LIFE-002）；0 表示任务结束后立即回到待命。"""

    idle_timeout_s: float = 0.0


@dataclass(frozen=True)
class OrgSpec:
    name: str
    roles: Mapping[str, RoleSpec]
    members: Mapping[str, MemberSpec] = field(default_factory=dict)
    knowledge: Mapping[str, KnowledgeSpec] = field(default_factory=dict)
    supervision: SupervisionSpec = field(default_factory=SupervisionSpec)
    lifecycle: LifecycleSpec = field(default_factory=LifecycleSpec)
    rate_limit: RateLimitSpec = field(default_factory=RateLimitSpec)
    workspace: WorkspaceSpec | None = None
    engine: EngineSpec | None = None
    # 具名模型档位：档位名 -> 实际模型名（F-AGENT-002）。角色写档位名时，
    # 换模型只需改这里一处，不必逐个改角色。
    models: Mapping[str, str] = field(default_factory=dict)

    def role(self, name: str) -> RoleSpec:
        try:
            return self.roles[name]
        except KeyError:
            raise PlatoonError(ERR_UNKNOWN_AGENT, reason=f"未定义角色 {name}") from None

    def model_for(self, name: str) -> str:
        """角色当前生效的模型名：声明值是档位名时解析为档位指向的模型。"""
        return self.resolve_model(self.role(name).model)

    def resolve_model(self, declared: str) -> str:
        """把角色声明里的 ``model`` 解析成实际模型名；不是档位名则原样返回。"""
        return self.models.get(declared, declared)

    def effective_idle_timeout_s(self, name: str) -> float:
        """角色生效的空闲休眠秒数：角色覆盖优先，其次顶层 lifecycle，默认 0。"""
        role = self.role(name)
        if role.idle_timeout_s is not None:
            return role.idle_timeout_s
        return self.lifecycle.idle_timeout_s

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
            if role.idle_timeout_s is not None:
                item["idle_timeout_s"] = role.idle_timeout_s
            if role.capabilities:
                item["capabilities"] = list(role.capabilities)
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
                "collab_timeout_s": self.supervision.collab_timeout_s,
            },
        }
        if self.lifecycle.idle_timeout_s != 0:
            result["lifecycle"] = {"idle_timeout_s": self.lifecycle.idle_timeout_s}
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
        if self.engine is not None:
            engine: dict[str, Any] = {
                "type": self.engine.type,
                "url": self.engine.url,
                "provider": self.engine.provider,
                "token_env": self.engine.token_env,
                "timeout_s": self.engine.timeout_s,
            }
            if self.engine.workspace is not None:
                engine["workspace"] = str(self.engine.workspace)
            if self.engine.trace_dir is not None:
                engine["trace_dir"] = str(self.engine.trace_dir)
            result["engine"] = engine
        if self.models:
            result["models"] = dict(self.models)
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
    engine = data.get("engine")
    if isinstance(engine, Mapping):
        resolved = dict(engine)
        for key in ("workspace", "trace_dir"):
            value = engine.get(key)
            if isinstance(value, str) and value.strip():
                path = Path(value).expanduser()
                if not path.is_absolute():
                    path = spec_path.parent / path
                resolved[key] = str(path)
        data["engine"] = resolved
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
            idle_timeout_s=(
                float(raw["idle_timeout_s"]) if "idle_timeout_s" in raw else None
            ),
            capabilities=tuple(raw.get("capabilities") or ()),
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
            collab_timeout_s=float(
                raw_supervision.get("collab_timeout_s", supervision.collab_timeout_s)
            ),
        )

    raw_lifecycle = data.get("lifecycle")
    lifecycle = LifecycleSpec()
    if raw_lifecycle is not None:
        lifecycle = LifecycleSpec(
            idle_timeout_s=float(raw_lifecycle.get("idle_timeout_s", lifecycle.idle_timeout_s))
        )

    rate_limit = RateLimitSpec()
    raw_lifecycle = data.get("lifecycle")
    if raw_lifecycle is not None:
        if not isinstance(raw_lifecycle, Mapping):
            _invalid("lifecycle", "lifecycle 必须是映射")
        if "idle_timeout_s" in raw_lifecycle:
            _validate_idle_timeout(raw_lifecycle["idle_timeout_s"], "lifecycle.idle_timeout_s")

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

    engine = None
    raw_engine = data.get("engine")
    if raw_engine is not None:
        engine = EngineSpec(
            type=str(raw_engine.get("type", "agent-runtime")),
            url=str(raw_engine.get("url", "http://127.0.0.1:7419")),
            provider=str(raw_engine.get("provider", "openai")),
            token_env=str(raw_engine.get("token_env", "AGENT_RUNTIME_TOKEN")),
            workspace=(Path(raw_engine["workspace"]) if raw_engine.get("workspace") is not None else None),
            trace_dir=(Path(raw_engine["trace_dir"]) if raw_engine.get("trace_dir") is not None else None),
            timeout_s=float(raw_engine.get("timeout_s", 120.0)),
        )

    models = {str(name): str(model) for name, model in _models(data).items()}

    return OrgSpec(
        name=data["org"],
        roles=roles,
        members=members,
        knowledge=knowledge,
        supervision=supervision,
        lifecycle=lifecycle,
        rate_limit=rate_limit,
        workspace=workspace,
        engine=engine,
        models=models,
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

        if "idle_timeout_s" in raw:
            _validate_idle_timeout(raw["idle_timeout_s"], f"{location}.idle_timeout_s")

        if "capabilities" in raw:
            _validate_capabilities(raw["capabilities"], f"{location}.capabilities")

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
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value <= 0
            ):
                _invalid(f"supervision.{field_name}", f"{field_name} 必须是正有限数")

    raw_lifecycle = data.get("lifecycle")
    if raw_lifecycle is not None:
        if not isinstance(raw_lifecycle, Mapping):
            _invalid("lifecycle", "lifecycle 必须是映射")
        if "idle_timeout_s" in raw_lifecycle:
            _validate_idle_timeout(raw_lifecycle["idle_timeout_s"], "lifecycle.idle_timeout_s")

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

    raw_engine = data.get("engine")
    if raw_engine is not None:
        if not isinstance(raw_engine, Mapping):
            _invalid("engine", "engine 必须是映射")
        engine_type = raw_engine.get("type", "agent-runtime")
        if not isinstance(engine_type, str) or engine_type.strip() != "agent-runtime":
            _invalid("engine.type", "type 当前只支持 agent-runtime")
        url = raw_engine.get("url", "http://127.0.0.1:7419")
        if (
            not isinstance(url, str)
            or not url.strip()
            or not url.strip().lower().startswith(("http://", "https://"))
        ):
            _invalid("engine.url", "url 必须是 http(s) 地址")
        provider = raw_engine.get("provider", "openai")
        if not isinstance(provider, str) or not provider.strip():
            _invalid("engine.provider", "provider 必须是非空字符串")
        token_env = raw_engine.get("token_env", "AGENT_RUNTIME_TOKEN")
        if not isinstance(token_env, str) or not token_env.strip():
            _invalid("engine.token_env", "token_env 必须是非空字符串")
        for key in ("workspace", "trace_dir"):
            value = raw_engine.get(key)
            if value is not None and (not isinstance(value, str) or not value.strip()):
                _invalid(f"engine.{key}", f"{key} 必须是非空字符串")
        timeout_s = raw_engine.get("timeout_s", 120.0)
        if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or timeout_s <= 0:
            _invalid("engine.timeout_s", "timeout_s 必须是正数")

    _validate_models(data)


def _validate_capabilities(value: Any, location: str) -> None:
    """F-COLLAB-002：能力标签必须是非空字符串组成的列表且不重复。"""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        _invalid(location, "capabilities 必须是非空字符串列表")
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str) or not item.strip():
            _invalid(location, "capabilities 必须是非空字符串列表")
        if item in seen:
            _invalid(location, f"capabilities 不能包含重复标签 {item}")
        seen.add(item)


def _validate_idle_timeout(value: Any, location: str) -> None:
    """F-LIFE-002：空闲休眠秒数必须是非负有限数（拒绝 bool、字符串、nan/inf）。"""
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0
    ):
        _invalid(location, "idle_timeout_s 必须是非负有限数")


def _validate_models(data: Mapping[str, Any]) -> None:
    """校验具名模型档位（F-AGENT-002）。

    - ``models`` 必须是 档位名 -> 模型名 的映射，两者都是非空字符串；
    - 档位名不能是保留字 ``scripted``，否则角色写 ``scripted`` 的含义会漂移；
    - 角色 ``model`` 既可以是档位名，也可以直接写模型名，两种都合法。
    """
    models = _models(data)
    for name, model in models.items():
        location = f"models.{name}"
        if not isinstance(name, str) or not name.strip():
            _invalid("models", "模型档位名必须是非空字符串")
        if name.strip() == SCRIPTED_MODEL:
            _invalid(location, f"模型档位名不能是保留字 {SCRIPTED_MODEL}")
        if not isinstance(model, str) or not model.strip():
            _invalid(location, "档位对应的模型名必须是非空字符串")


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


def _models(data: Mapping[str, Any]) -> Mapping[str, Any]:
    models = data.get("models")
    if models is None:
        return {}
    if not isinstance(models, Mapping):
        _invalid("models", "models 必须是 档位名 -> 模型名 的映射")
    return models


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
