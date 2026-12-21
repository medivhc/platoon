# P108 · 按需激活与休眠（F-LIFE-002）

- 分支：`p108-next`（基于 `origin/main@ca1eb95`）
- 日期：2026-12-21
- 类型：能力补齐（FEATURES.md `F-LIFE-002`，此前标记为 `[后续]` 且无实现、无测试）
- 范围：`lifecycle.idle_timeout_s` 与角色级 `idle_timeout_s` 配置、空闲到期休眠与 `agent_slept` 事件、待命零模型调用/零预算、新任务唤醒、暂停/退出保护、非法配置拒绝与旧录制兼容
- 功能点：`F-LIFE-002` 按需激活与休眠 [后续]

## 1. 能力说明

组织声明新增两个可选配置：

- 顶层 `lifecycle.idle_timeout_s`：全局空闲休眠秒数，非负有限数，默认 `0`。
- 角色级 `roles.<name>.idle_timeout_s`：单角色覆盖全局值，非负有限数；省略时沿用全局值。

`0` 保持旧行为：任务一结束立即回到 `standby`。正数时：

1. 处于 `standby` 的 agent 收到分配给它的任务后自动激活为 `active` 并正常执行回合；
2. 在仍有 `accepted` / `running` 任务时保持 `active`，空闲计时持续重置；
3. 最后一个任务结束（或取消）且没有新的接受中/执行中任务后，从该时刻起按单调时钟保持
   `active` 至多阈值秒数；到期转入 `standby`，并在监督事件追加一条
   `agent_slept`（`agent` 为角色名、`task` 为 `null`）；同一段空闲只记录一次；
4. 休眠期间不触发任何回合、不产生模型调用、不改变预算用量；新任务到达时自动重新激活并正常
   执行，完成后按阈值再次进入空闲/休眠段；
5. `suspended` 与 `exited` 状态不会被空闲计时改写，也不会为它们记录 `agent_slept`；
6. 角色级阈值优先于全局阈值，因此配置更短的角色会先回到待命，其余角色按全局阈值计时。

`platoon validate --json` 摘要新增 `lifecycle`：

```json
{
  "lifecycle": {
    "idle_timeout_s": 30.0,
    "effective_idle_timeout_s": {"pm": 30.0, "dev": 5.0, "qa": 30.0}
  }
}
```

其中 `idle_timeout_s` 为顶层全局值，`effective_idle_timeout_s` 为每个角色实际生效的值
（角色覆盖优先）。录制中的 `org` 片段保留已配置的 `lifecycle` 与角色级 `idle_timeout_s`；
`OrgSpec.to_dict()` 仅在全局阈值非零时输出 `lifecycle`，角色覆盖非 `None` 时输出。缺少这些
字段的旧录制按默认 `0` 解析，保持回放与对比兼容；回放使用逻辑时钟，不凭空触发休眠事件。

## 2. 校验规则

| 入口 / 场景 | 非法输入 | 结果 |
| --- | --- | --- |
| `lifecycle` | 非映射（如字符串） | 抛 `PlatoonError(code="invalid_org_spec", location="lifecycle")`，不启动组织、不调用模型 |
| `lifecycle.idle_timeout_s` | 负数、bool、字符串、`nan`、`inf` / `-inf` | 抛 `invalid_org_spec`，`location == "lifecycle.idle_timeout_s"` |
| `roles.<name>.idle_timeout_s` | 负数、bool、字符串、`nan`、`inf` / `-inf` | 抛 `invalid_org_spec`，`location == "roles.<name>.idle_timeout_s"` |
| CLI `platoon validate <file> --json` | 上述非法声明 | 非零退出，stderr 含 `invalid_org_spec` 且无 traceback |
| 缺省 / 旧声明 | 未配置 `lifecycle` 或角色覆盖 | 按 `0` 解析；任务结束立即回到 `standby`，不产生 `agent_slept` |
| 旧录制 | 录制 `org` 缺少 `lifecycle` / 角色 `idle_timeout_s` | 按默认 `0` 回放与对比成功，任务结果与人类操作位置不变 |

正数与 `0` 均被接受；布尔被当作数值的常见陷阱（`True` / `False` 是 `int` 子类）显式拒绝。
未新增错误码，复用已有 `invalid_org_spec`。

## 3. 测试与自查

新增 `tests/e2e/test_life_idle.py`（`@pytest.mark.feature("F-LIFE-002")`、`@pytest.mark.later`），
全部通过 harness 的公开组织/API 入口运行：

| 用例 | 场景 | 关键断言 |
| --- | --- | --- |
| `test_F_LIFE_002_a_default_zero_returns_to_standby_immediately` | F-LIFE-002-a | 默认缺省下待命 agent 收到任务后 `active`，任务取消结束立即回 `standby`，无 `agent_slept` 事件 |
| `test_F_LIFE_002_b_idle_timeout_keeps_active_then_sleeps_once` | F-LIFE-002-b | 正阈值完成任务后先在阈值内保持 `active`，到期转 `standby`；监督事件恰有一条 `agent_slept`（`task is None`），继续等待不重复记录 |
| `test_F_LIFE_002_c_sleeping_consumes_no_calls_and_new_task_wakes` | F-LIFE-002-c | 休眠窗口内状态、模型调用次数、预算与用量天然不变；新任务到达后重新执行并再次休眠，调用次数随真实回合增加，新增第二条 `agent_slept` |
| `test_F_LIFE_002_d_role_override_beats_global_and_validate_reports_it` | F-LIFE-002-d | 角色级短阈值先于全局阈值休眠且另一角色仍 `active`；`validate --json` 的 `lifecycle.idle_timeout_s` 与 `effective_idle_timeout_s` 报告全局及各角色生效值 |
| `test_F_LIFE_002_e_suspended_and_exited_are_not_rewritten_by_idle_timeout` | F-LIFE-002-e | 连续违规后 `suspended` 的 agent 与组织停止后全部 `exited` 的 agent 在超过阈值后状态保持不变，且无对应 `agent_slept` |
| `test_F_LIFE_002_f_invalid_lifecycle_idle_timeout_is_rejected`（5 组参数化） | F-LIFE-002-f | `-1` / `True` / `"1"` / `nan` / `inf` 均按 `invalid_org_spec` 拒绝且 `location` 为 `lifecycle.idle_timeout_s` |
| `test_F_LIFE_002_f_invalid_role_idle_timeout_is_rejected`（5 组参数化） | F-LIFE-002-f | `-0.5` / `False` / `"fast"` / `nan` / `-inf` 均拒绝且 `location` 为 `roles.dev.idle_timeout_s` |
| `test_F_LIFE_002_f_non_mapping_lifecycle_is_rejected` | F-LIFE-002-f | `lifecycle: "always"` 拒绝且 `location == "lifecycle"` |
| `test_F_LIFE_002_f_cli_validate_rejects_bad_lifecycle_without_traceback` | F-LIFE-002-f | 真实 CLI `validate --json` 对负数阈值返回非零、stderr 含 `invalid_org_spec`、无 traceback |
| `test_F_LIFE_002_g_recording_keeps_lifecycle_and_old_recordings_replay` | F-LIFE-002-g | 录制 `org` 保留 `lifecycle` 与角色覆盖；回放成功、`compare` 无差异；删除新字段模拟旧录制后仍可回放且对比无差异 |

实现位置：`src/platoon/spec.py`（`LifecycleSpec`、校验、`to_dict`、`effective_idle_timeout_s`）、
`src/platoon/agent.py`（空闲计时、`sync_activity`、`check_idle`、唤醒/重置）、
`src/platoon/org.py`（每 tick 检查到期、记录 `agent_slept` 并发布快照）、
`src/platoon/cli_commands.py`（`validate --json` 的 `lifecycle` 摘要）。

反向自查记录（临时修改后均用 `git checkout --` 恢复并复测）：

- 反向自查一：在 `AgentRunner.check_idle` 中提前 `return False` 禁用空闲转待命，运行
  `tests/e2e/test_life_idle.py`：`3 failed, 15 passed in 30.80s`，失败项为
  `test_F_LIFE_002_b/c/d`，确认时序保持在 `active` / 到期休眠 / 角色差异断言确实依赖真实状态转换。
- 反向自查二：在 `_validate_idle_timeout` 开头直接 `return` 跳过校验，运行非法配置相关用例：
  `11 failed, 1 passed, 6 deselected in 0.18s`（唯一通过的为非映射 `lifecycle` 用例，它由
  `lifecycle` 映射类型校验拒绝），确认负数/布尔/字符串/`nan`/`inf` 拒绝与 `location` 断言真实生效。

定向回归命令与结果：

```text
PYTHONPATH=src ... python -m pytest \
  tests/e2e/test_life_idle.py tests/e2e/test_life.py tests/e2e/test_contract.py \
  tests/e2e/test_sup.py tests/cli/test_cli_features.py tests/cli/test_cli_exit_contract.py \
  tests/cli/test_org_template.py tests/tools/test_check_docs.py tests/acceptance/test_e2e_release.py -q
133 passed in 10.27s
```

说明：本轮按“先提交行为契约与场景文档，再实现能力与用例”的顺序推进，未另行保留红灯阶段
日志；真实断言有效性由上面的两轮反向自查与全量回归共同证明。

## 4. 文档与示例同步

- `FEATURES.md`：补全 `F-LIFE-002` 对外行为契约（配置、状态转换、事件、零消耗、校验、录制兼容）。
- `docs/specs/life-scenarios.md`：新增 F-LIFE-002-a ～ g 的 Given / When / Then 场景。
- `docs/USER-GUIDE.md`：组织声明示例与字段表加入 `lifecycle.idle_timeout_s` /
  `roles.<name>.idle_timeout_s`，能力边界补充空闲休眠行为，计数同步为 `929 passed, 6 skipped`。
- `README.md`、`CHANGELOG.md`、`docs/ROADMAP.md`：同步当前计数、P108 验收索引/分节与变更条目。
- `docs/acceptance/INDEX.md`：运行 `python tools/acceptance_matrix.py --write` 重新生成验收矩阵。

## 5. 最终验证结果（2026-12-21）

- 全量测试（独占执行）：
  `PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q`：
  `929 passed, 6 skipped`（935 条收集）。
- `PYTHONPATH=src uv run --no-sync -p 3.12 python tools/check_docs.py --verify-count`：通过
  （18 个子命令，测试计数 `929 passed / 6 skipped`）。
- `python3 tools/check_cli_examples.py`：通过（18 个子命令、34 条子命令示例、9 条顶层示例）。
- `python3 tools/check_trace.py --all`：通过（89 个功能点，MVP 覆盖 `51/51`）；
  `F-LIFE-002` 已从“尚无测试的功能点”列表消失。
- `python3 tools/acceptance_matrix.py --check`：通过（144 篇记录）。
- `python3 tools/check_health.py`：通过（47 个模块，最大 `httpapi.py` 964 行，上限 1000）。
- 本环境未安装 `ruff` 与 `mypy`，未执行这两项检查，不伪造结果。

## 6. 边界

本轮只实现 `F-LIFE-002` 空闲休眠配置、状态转换、监督事件、校验与录制兼容及其测试和文档；
不改变任务状态机、优先级调度、HTTP 路由、错误码目录、录制版本、依赖或版本号，不创建 tag。
回放/对比继续使用逻辑时钟，不模拟墙钟休眠。
