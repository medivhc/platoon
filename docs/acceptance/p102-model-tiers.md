# P102 验收记录：具名模型档位（F-AGENT-002）

日期：2026-12-20
分支：`p102-next`（基于 `origin/main@d7152b5`）
功能点：`F-AGENT-002` 模型档位 [V2]

## 1. 能力说明

组织声明新增顶层 `models` 映射：

```yaml
org: tiered

roles:
  pm:
    reports_to: null
    budget: 10000
    model: strong          # 引用档位，而不是直接写模型名
  dev:
    reports_to: pm
    budget: 10000
    model: cheap

models:
  strong: gpt-5
  cheap: gpt-5-mini
```

- 角色 `model` 写档位名时，运行时使用档位指向的模型；写普通模型名（含保留字
  `scripted`）时行为与之前完全一致。
- 换档只改 `models` 里一行，所有引用该档位的角色一起换，不需要逐个改角色声明。
- 一个档位可被多个角色共用。
- `agents()` 与 `platoon validate --json` 的 `effective_models` 报告当前真正生效的模型名。

## 2. 校验规则

| 情况 | 结果 |
| --- | --- |
| `models` 不是映射 | `invalid_org_spec`，位置 `models` |
| 档位名为空 | `invalid_org_spec`，位置 `models` |
| 档位名等于保留字 `scripted` | `invalid_org_spec`，位置 `models.scripted` |
| 档位对应的模型名为空 | `invalid_org_spec`，位置 `models.<档位名>` |
| 档位模型不可用 | 启动失败 `model_unavailable`，原因给真实模型名 |

保留字 `scripted` 不允许被档位占用，否则“角色写 `scripted` 由脚本模型驱动”这条既有语义
会随声明漂移。

## 3. 用例清单（`tests/e2e/test_agent_tiers.py`，8 条）

| 用例 | 验证的行为 |
| --- | --- |
| `test_F_AGENT_002_a` | 角色引用档位时使用档位模型，`agents()` 报告生效模型，未用到的档位模型无请求 |
| `test_F_AGENT_002_b` | 只改档位指向（角色声明不动）即切换全部引用该档位的角色 |
| `test_F_AGENT_002_c` | 同一档位服务多个角色，两个角色各自交付 |
| `test_F_AGENT_002_d` | 未声明档位时 `model` 仍是模型名本身，`scripted` 语义不变 |
| `test_F_AGENT_002_e` | 档位模型不可用时启动失败，原因含真实模型名，不换用其它模型 |
| `test_F_AGENT_002_f` | 档位名占用保留字 `scripted` 被拒绝，位置 `models.scripted` |
| `test_F_AGENT_002_g` | 档位模型名为空被拒绝，位置 `models.blank` |
| `test_F_AGENT_002_h` | `platoon validate --json` 输出 `models` 与 `effective_models` |

## 4. 真实执行结果

```
$ uv run --no-sync -p 3.13 python -m pytest tests/e2e/test_agent_tiers.py -q
8 passed

$ uv run --no-sync -p 3.13 python -m pytest \
    tests/e2e tests/cli tests/unit tests/platform tests/tools tests/contract -q
631 passed, 2 skipped in 68.40s
```

跳过项为既有基线噪声：`tests/cli/test_http_api.py:1241`（tracekit 未启用时 redispatch 事件
不可观测）与 `tests/platform/test_powershell_syntax.py:31`（本机没有 pwsh）。

## 5. 反向自查

两轮都是改坏实现后观察用例是否真的失败，而不是只看“通过”。

1. 把 `OrgSpec.resolve_model` 改成恒等映射（不再查档位表）：
   `5 failed, 3 passed` —— `a` / `b` / `c` / `e` / `h` 立即失败，确认断言打在真实解析分支上。
2. 删掉保留字 `scripted` 校验：`1 failed, 7 passed` —— 仅 `f` 失败，确认校验真的生效。

两轮改动均已 `git checkout` 还原，工作树无残留。

## 6. 未覆盖 / 明确不做

- 不做按档位的自动路由、成本排序或运行期热切换；档位只在启动时解析一次。
- 不引入模型目录与能力矩阵（仍属 `F-INTEL-*`）。
- 未改变任务状态机、调度、HTTP 路由、录制格式、依赖或版本号。
