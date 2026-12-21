"""内置组织声明模板（F-ORG-005）。

模板只提供可直接校验、可直接启动的 YAML 起点，生成过程不启动组织、不调用模型。
新增模板时在 ``_TEMPLATES`` 注册一个 ``OrgTemplate``，并确保声明能被 ``load_spec`` 接受。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OrgTemplate:
    """一份内置组织声明模板及其稳定元数据。"""

    name: str
    title: str
    description: str
    org: str
    roles: tuple[str, ...]
    content: str


SOFTWARE_TEAM = OrgTemplate(
    name="software-team",
    title="软件小队",
    description="软件小队模板：PM 负责拆解与验收，dev 负责实现，qa 负责回归测试。",
    org="software-team",
    roles=("pm", "dev", "qa"),
    content=(
        "# 软件小队：PM 负责拆解与验收，dev 负责实现，qa 负责回归测试。\n"
        "# 可按团队实际职责修改角色、预算与工具，再执行 `platoon validate org.yaml` 并启动。\n"
        "org: software-team\n"
        "roles:\n"
        "  pm:\n"
        "    reports_to: null\n"
        "    budget: 10000\n"
        "    model: scripted\n"
        "  dev:\n"
        "    reports_to: pm\n"
        "    tools: [read_file, write_file, run_tests]\n"
        "    budget: 10000\n"
        "    model: scripted\n"
        "  qa:\n"
        "    reports_to: pm\n"
        "    tools: [read_file, run_tests]\n"
        "    budget: 10000\n"
        "    model: scripted\n"
    ),
)


_TEMPLATES: dict[str, OrgTemplate] = {SOFTWARE_TEAM.name: SOFTWARE_TEAM}


def template_names() -> tuple[str, ...]:
    """按名称排序列出内置模板名，保证列表与错误提示稳定。"""
    return tuple(sorted(_TEMPLATES))


def get_template(name: str) -> OrgTemplate:
    """按名称取模板；未知名称抛 ``KeyError`` 由 CLI 转成参数错误。"""
    return _TEMPLATES[name]


def list_templates() -> list[dict[str, object]]:
    """返回稳定的机器可读模板摘要，按模板名排序。"""
    return [
        {
            "name": template.name,
            "title": template.title,
            "description": template.description,
            "org": template.org,
            "roles": list(template.roles),
        }
        for template in (_TEMPLATES[name] for name in template_names())
    ]
