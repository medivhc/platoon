"""组织声明的读取与校验：YAML -> 不可变的 OrgSpec / RoleSpec。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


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
class KnowledgeSpec:
    key: str
    owner: str
    value: Any


@dataclass(frozen=True)
class WorkspaceSpec:
    repo: Path
    test: str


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
    knowledge: Mapping[str, KnowledgeSpec] = field(default_factory=dict)
    supervision: SupervisionSpec = field(default_factory=SupervisionSpec)
    workspace: WorkspaceSpec | None = None

    def role(self, name: str) -> RoleSpec:
        raise NotImplementedError("OrgSpec.role 尚未实现")

    def top_level_roles(self) -> tuple[str, ...]:
        raise NotImplementedError("OrgSpec.top_level_roles 尚未实现")

    def subordinates(self, name: str) -> tuple[str, ...]:
        raise NotImplementedError("OrgSpec.subordinates 尚未实现")

    def to_dict(self) -> dict[str, Any]:
        raise NotImplementedError("OrgSpec.to_dict 尚未实现")


def load_spec(path: Path) -> OrgSpec:
    """读取并校验一个组织声明文件。"""
    raise NotImplementedError("load_spec 尚未实现")


def parse_spec(data: Mapping[str, Any]) -> OrgSpec:
    """把已解析的 YAML 数据转换成不可变规格。"""
    raise NotImplementedError("parse_spec 尚未实现")


def validate_spec(data: Mapping[str, Any]) -> None:
    """校验声明；非法时抛 ``PlatoonError(invalid_org_spec)``。"""
    raise NotImplementedError("validate_spec 尚未实现")
