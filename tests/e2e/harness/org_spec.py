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


@dataclass
class OrgSpec:
    name: str = "test-org"
    roles: dict[str, dict[str, Any]] = field(default_factory=dict)
    knowledge: dict[str, dict[str, Any]] = field(default_factory=dict)
    supervision: dict[str, Any] = field(
        default_factory=lambda: {
            # 测试里把时间阈值压到很短，避免用例变慢
            "heartbeat_timeout_s": 0.5,
            "max_rejections": 2,
            "max_violations": 2,
        }
    )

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
    ) -> "OrgSpec":
        self.roles[name] = {
            "reports_to": reports_to,
            "subscribe": subscribe or [],
            "tools": tools or [],
            "budget": budget,
            "model": model,
        }
        return self

    def knowledge_entry(self, key: str, *, owner: str, value: Any) -> "OrgSpec":
        self.knowledge[key] = {"owner": owner, "value": value}
        return self

    def with_supervision(self, **overrides: Any) -> "OrgSpec":
        self.supervision.update(overrides)
        return self

    # ---- 输出 ----------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return copy.deepcopy(
            {
                "org": self.name,
                "roles": self.roles,
                "knowledge": self.knowledge,
                "supervision": self.supervision,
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
        .role("dev", reports_to="pm", subscribe=["org/eng/dev/**"], tools=["write_code"])
        .role("qa", reports_to="pm", subscribe=["org/eng/qa/**"], tools=["run_tests"])
        .knowledge_entry("policy/code-style", owner="pm", value="PEP 8")
    )
