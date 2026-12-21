"""组织声明（F-ORG-001 的输入）的构建器。

测试用它拼出一份组织声明并写成 YAML 文件，再交给被测系统启动。
声明格式是 Platoon 对用户暴露的外部契约，因此放在 e2e 层定义。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .timing import scaled


@dataclass
class OrgSpec:
    name: str = "test-org"
    roles: dict[str, dict[str, Any]] = field(default_factory=dict)
    members: dict[str, dict[str, Any]] = field(default_factory=dict)
    knowledge: dict[str, dict[str, Any]] = field(default_factory=dict)
    workspace: dict[str, str] | None = None
    supervision: dict[str, Any] = field(
        default_factory=lambda: {
            # 测试里把时间阈值压到很短，避免用例变慢；慢机器可用
            # PLATOON_TEST_TIME_SCALE 统一放大。
            "heartbeat_timeout_s": scaled(0.5),
            "max_rejections": 2,
            "max_violations": 2,
            "max_invalid_outputs": 2,
        }
    )
    rate_limit: dict[str, Any] | None = None
    lifecycle: dict[str, Any] | None = None
    engine: dict[str, Any] | None = None
    models: dict[str, str] = field(default_factory=dict)

    # ---- 构建 ----------------------------------------------------------
    def role(
        self,
        name: str,
        *,
        reports_to: str | None = None,
        subscribe: list[str] | None = None,
        tools: list[str] | None = None,
        budget: int = 10_000,
        model: str = "scripted",
        duty: str | None = None,
        idle_timeout_s: float | None = None,
        capabilities: list[str] | None = None,
    ) -> OrgSpec:
        self.roles[name] = {
            "reports_to": reports_to,
            "subscribe": subscribe or [],
            "tools": tools or [],
            "budget": budget,
            "model": model,
        }
        if duty is not None:
            self.roles[name]["duty"] = duty
        if idle_timeout_s is not None:
            self.roles[name]["idle_timeout_s"] = idle_timeout_s
        if capabilities is not None:
            self.roles[name]["capabilities"] = capabilities
        return self

    def member(
        self,
        name: str,
        *,
        role: str = "member",
        display_name: str | None = None,
    ) -> OrgSpec:
        """声明一个人类成员（P4）；不声明时运行时补一个 owner=human。"""
        self.members[name] = {"role": role}
        if display_name is not None:
            self.members[name]["display_name"] = display_name
        return self

    def with_workspace(self, repo: str, test: str) -> OrgSpec:
        """工作区：一个代码仓库（本地路径）及其测试命令（F-AGENT-004）。"""
        self.workspace = {"repo": repo, "test": test}
        return self

    def knowledge_entry(self, key: str, *, owner: str, value: Any) -> OrgSpec:
        self.knowledge[key] = {"owner": owner, "value": value}
        return self

    def with_supervision(self, **overrides: Any) -> OrgSpec:
        self.supervision.update(overrides)
        return self

    def with_rate_limit(self, *, max_requests: int, window_s: float) -> OrgSpec:
        """外部请求限流（F-SUP-006）：在 window_s 秒窗口内最多接受 max_requests 次。"""
        self.rate_limit = {"max_requests": max_requests, "window_s": window_s}
        return self

    def with_lifecycle(self, **values: Any) -> OrgSpec:
        """生命周期配置（F-LIFE-002）：例如 idle_timeout_s 空闲休眠阈值。"""
        self.lifecycle = {**(self.lifecycle or {}), **values}
        return self

    def model_tier(self, name: str, model: str) -> OrgSpec:
        """声明一个具名模型档位（F-AGENT-002）：档位名 -> 实际模型名。"""
        self.models[name] = model
        return self

    def with_engine(
        self,
        *,
        url: str,
        provider: str = "openai",
        token_env: str = "AGENT_RUNTIME_TOKEN",
        workspace: str | None = None,
        trace_dir: str | None = None,
        timeout_s: float | None = None,
    ) -> OrgSpec:
        """外部执行引擎（F-AGENT-010）：非脚本角色的决策经该引擎产生。"""
        self.engine = {
            "type": "agent-runtime",
            "url": url,
            "provider": provider,
            "token_env": token_env,
        }
        if workspace is not None:
            self.engine["workspace"] = workspace
        if trace_dir is not None:
            self.engine["trace_dir"] = trace_dir
        if timeout_s is not None:
            self.engine["timeout_s"] = timeout_s
        return self

    # ---- 输出 ----------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return copy.deepcopy(
            {
                "org": self.name,
                "roles": self.roles,
                **({"members": self.members} if self.members else {}),
                "knowledge": self.knowledge,
                "supervision": self.supervision,
                **({"workspace": self.workspace} if self.workspace else {}),
                **({"rate_limit": self.rate_limit} if self.rate_limit else {}),
                **({"lifecycle": self.lifecycle} if self.lifecycle else {}),
                **({"engine": self.engine} if self.engine else {}),
                **({"models": self.models} if self.models else {}),
            }
        )

    def write(self, path: Path) -> Path:
        path.write_text(yaml.safe_dump(self.to_dict(), allow_unicode=True, sort_keys=False))
        return path


def mvp_org() -> OrgSpec:
    """MVP 验收场景用的标准组织：PM → Dev、PM → QA，人类是 PM 的上级。"""
    return (
        OrgSpec(name="mvp")
        .role("pm", reports_to=None, subscribe=["org/eng/**"])
        .role("dev", reports_to="pm", subscribe=["org/eng/dev/**"], tools=["read_file", "write_file"])
        .role("qa", reports_to="pm", subscribe=["org/eng/qa/**"], tools=["read_file", "run_tests"])
        .knowledge_entry("policy/code-style", owner="pm", value="PEP 8")
    )
