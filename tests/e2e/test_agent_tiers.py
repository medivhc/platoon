"""第 13 节 F-AGENT-002 模型档位：角色引用具名档位，换档位只改声明一处。

档位是组织声明里 `models: {档位名: 模型名}` 的映射。角色 `model` 写档位名时，
运行时用档位指向的模型做决策；把档位指向另一个模型，所有引用该档位的角色一起换，
不需要逐个改角色声明。写普通模型名（含 `scripted`）的行为保持不变。
"""

from __future__ import annotations

import json

import pytest

from tests.e2e.flows import delegate_to_dev
from tests.e2e.harness import (
    ERR_INVALID_ORG_SPEC,
    ERR_MODEL_UNAVAILABLE,
    expect_error,
    reply,
    turn,
    wait_until,
)

STRONG = "tier-strong"
CHEAP = "tier-cheap"
STRONG_MODEL = "fake-strong"
CHEAP_MODEL = "fake-cheap"


def _tiered(spec, *, dev_tier: str = STRONG):
    """pm/qa 仍走 scripted，dev 引用档位；档位指向替身大模型的模型名。"""
    spec.model_tier(STRONG, STRONG_MODEL).model_tier(CHEAP, CHEAP_MODEL)
    spec.roles["dev"]["model"] = dev_tier
    return spec


@pytest.mark.feature("F-AGENT-002")
def test_F_AGENT_002_a_role_referencing_a_tier_uses_the_tier_model(spec, launch, model, llm):
    llm.answer(STRONG_MODEL, reply("deliver", status="success", artifact="login.py"))
    org = launch(_tiered(spec))

    # agents() 暴露当前生效的模型，而不是档位名本身。
    assert org.agents()["dev"]["model"] == STRONG_MODEL
    _, child = delegate_to_dev(org, model, pm_after=[turn("accept")])
    t = org.wait_task(child["id"], "succeeded")
    assert t["result"]["artifact"] == "login.py"

    wait_until(
        lambda: llm.requests_for(STRONG_MODEL),
        lambda r: len(r) >= 1,
        what=f"档位 {STRONG} 指向的模型 {STRONG_MODEL} 收到请求",
    )
    assert llm.requests_for(CHEAP_MODEL) == []


@pytest.mark.feature("F-AGENT-002")
def test_F_AGENT_002_b_repointing_a_tier_switches_every_role_that_references_it(
    spec, api, launch, model, llm, record_dir, tmp_path
):
    # 角色声明一个字都不改，只把档位指向另一个模型。
    _tiered(spec)
    spec.models[STRONG] = CHEAP_MODEL
    llm.answer(CHEAP_MODEL, reply("deliver", status="success", artifact="login.py"))
    org = launch()

    assert org.agents()["dev"]["model"] == CHEAP_MODEL
    _, child = delegate_to_dev(org, model, pm_after=[turn("accept")])
    org.wait_task(child["id"], "succeeded")

    wait_until(
        lambda: llm.requests_for(CHEAP_MODEL),
        lambda r: len(r) >= 1,
        what=f"改档后模型 {CHEAP_MODEL} 收到请求",
    )
    assert llm.requests_for(STRONG_MODEL) == []


@pytest.mark.feature("F-AGENT-002")
def test_F_AGENT_002_c_one_tier_can_serve_several_roles(spec, launch, model, llm):
    """两个角色引用同一档位：档位模型收到两个角色的请求，角色声明互不相关。"""
    spec.model_tier(STRONG, STRONG_MODEL)
    spec.roles["dev"]["model"] = STRONG
    spec.roles["qa"]["model"] = STRONG
    llm.answer(
        STRONG_MODEL,
        reply("deliver", status="success", artifact="login.py"),
        reply("deliver", status="success", artifact="review.md"),
    )
    org = launch()

    assert org.agents()["dev"]["model"] == STRONG_MODEL
    assert org.agents()["qa"]["model"] == STRONG_MODEL

    # 两个角色都由同一档位模型驱动：各自收到一个任务，各自交付。
    dev_task = org.submit("实现登录接口", "单测通过", to="dev")
    qa_task = org.submit("评审登录接口", "评审通过", to="qa")
    assert org.wait_task(dev_task, "succeeded")["result"]["artifact"] == "login.py"
    assert org.wait_task(qa_task, "succeeded")["result"]["artifact"] == "review.md"

    wait_until(
        lambda: llm.requests_for(STRONG_MODEL),
        lambda r: len(r) >= 2,
        what="档位模型收到 dev 与 qa 的请求",
    )


@pytest.mark.feature("F-AGENT-002")
def test_F_AGENT_002_d_plain_model_names_keep_working_without_tiers(spec, launch, model, llm):
    """不声明档位时，`model` 仍是模型名本身；`scripted` 仍是脚本模型。"""
    spec.roles["dev"]["model"] = "fake-plain"
    llm.answer("fake-plain", reply("deliver", status="success", artifact="login.py"))
    org = launch()

    assert org.agents()["dev"]["model"] == "fake-plain"
    assert org.agents()["pm"]["model"] == "scripted"
    _, child = delegate_to_dev(org, model, pm_after=[turn("accept")])
    org.wait_task(child["id"], "succeeded")
    wait_until(
        lambda: llm.requests_for("fake-plain"),
        lambda r: len(r) >= 1,
        what="未声明档位时按模型名直接调用",
    )


@pytest.mark.feature("F-AGENT-002")
def test_F_AGENT_002_e_unavailable_tier_model_fails_launch_with_the_real_model_name(
    spec, api, model, llm, record_dir, tmp_path
):
    """档位模型不可用时，启动失败并指出真实模型名，而不是档位名。"""
    _tiered(spec)
    llm.unavailable(STRONG_MODEL)
    path = spec.write(tmp_path / "org.yaml")

    err = expect_error(
        lambda: api.launch(path, model=model, llm=llm, record_dir=record_dir),
        ERR_MODEL_UNAVAILABLE,
    )
    assert STRONG_MODEL in str(err.reason)
    assert llm.requests == []
    assert model.calls == []


@pytest.mark.feature("F-AGENT-002")
def test_F_AGENT_002_f_tier_named_scripted_is_rejected(spec, api, model, llm, record_dir, tmp_path):
    """档位名不能占用保留字 `scripted`，否则角色写 `scripted` 的含义会漂移。"""
    spec.model_tier("scripted", STRONG_MODEL)
    path = spec.write(tmp_path / "org.yaml")

    err = expect_error(
        lambda: api.launch(path, model=model, llm=llm, record_dir=record_dir),
        ERR_INVALID_ORG_SPEC,
    )
    assert err.location == "models.scripted"
    assert model.calls == []


@pytest.mark.feature("F-AGENT-002")
def test_F_AGENT_002_g_tier_with_empty_model_is_rejected(spec, api, model, llm, record_dir, tmp_path):
    spec.model_tier("blank", "   ")
    path = spec.write(tmp_path / "org.yaml")

    err = expect_error(
        lambda: api.launch(path, model=model, llm=llm, record_dir=record_dir),
        ERR_INVALID_ORG_SPEC,
    )
    assert err.location == "models.blank"
    assert "非空" in str(err.reason)


@pytest.mark.feature("F-AGENT-002")
def test_F_AGENT_002_h_validate_reports_tiers_and_effective_models(tmp_path):
    """`platoon validate --json` 同时给出档位表与每个角色当前生效的模型。"""
    from tests.support import run_cli

    spec_yaml = (
        "org: tier-org\n"
        "roles:\n"
        "  pm:\n"
        "    reports_to: null\n"
        "    budget: 100\n"
        "    model: strong\n"
        "  dev:\n"
        "    reports_to: pm\n"
        "    budget: 100\n"
        "    model: scripted\n"
        "models:\n"
        "  strong: gpt-x\n"
    )
    path = tmp_path / "org.yaml"
    path.write_text(spec_yaml, encoding="utf-8")

    result = run_cli(["validate", str(path), "--json"], cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["models"] == {"strong": "gpt-x"}
    assert summary["effective_models"] == {"pm": "gpt-x", "dev": "scripted"}
