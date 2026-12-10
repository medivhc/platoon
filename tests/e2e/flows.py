"""多个用例共用的剧本片段。只组合 harness 的公开能力，不含断言。"""

from __future__ import annotations

from typing import Any

from tests.e2e.harness import WAIT, OrgHarness, ScriptedModel, turn

GOAL = "实现登录接口"
ACCEPT = "单测全部通过"


def delegate_to_dev(
    org: OrgHarness,
    model: ScriptedModel,
    *,
    dev: list[dict[str, Any]] = (),
    pm_after: list[dict[str, Any]] = (),
    wait_states: tuple[str, ...] = (),
) -> tuple[str, dict[str, Any]]:
    """人类 → pm → dev：pm 把目标原样委派给 dev。

    dev    dev 收到任务后的回合
    pm_after  pm 在委派之后的回合；每个回合各占一轮（如每次处理一份交付）
    返回 (根任务 id, dev 的子任务)
    """
    pm = [turn("delegate", to="dev", goal=GOAL, acceptance=ACCEPT), WAIT]
    for t in pm_after:
        pm += [t, WAIT]
    model.script("pm", *pm)
    model.script("dev", *dev)
    root = org.submit("交付登录功能", "可以登录", to="pm")
    child = org.wait_child(root, "dev", *wait_states)
    return root, child


def deliver_ok(artifact: str = "login.py") -> dict[str, Any]:
    return turn("deliver", status="success", artifact=artifact)
