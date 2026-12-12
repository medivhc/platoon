# 08 速查

## 命令

```bash
pip install -e ".[dev]"
pre-commit install

pytest -q                                   # 全部（本地：未实现显示为红）
PLATOON_PENDING=xfail pytest -q             # CI 模式：未实现记为 xfail
pytest -q -k F_TASK_005                     # 某个功能点
pytest -q tests/e2e/test_sup.py             # 某个模块
pytest -q tests/harness_selftest            # 测试基础设施自检
python tools/check_trace.py                 # MVP 可追溯性
python tools/check_trace.py --all           # 全部功能点
ruff check . && ruff format --check . && mypy

# CI 摘要（本地生成）
PLATOON_PENDING=xfail pytest -q --junitxml=report.xml; python tools/ci_summary.py report.xml

# GitHub（需要节点有相应权限）
gh issue list --label phase:1
gh pr checks <编号>
gh run list --branch main --limit 5
```

## 文件地图

| 路径 | 是什么 | 谁能改 |
| --- | --- | --- |
| `AGENTS.md` | 开发约定 | 协调者（PR） |
| `FEATURES.md` | 功能点（契约） | 负责人确认后 |
| `docs/VISION.md` | 产品愿景、已定决策、待讨论 | 协调者，决策须负责人确认 |
| `docs/specs/` | 场景（契约） | 负责人确认后 |
| `docs/DESIGN.md` | 内部设计（W-01 之后存在） | 架构，协调者批准 |
| `docs/coordinator/` | 本手册 | 协调者 |
| `docs/research/` | 调研 | 调研节点 |
| `tests/e2e/harness/` | 测试接缝与契约 | 协调者批准 + 架构评审 |
| `tests/e2e/test_*.py` | 用例 | 只在第 4 步编写；之后修改须协调者批准 |
| `tests/harness_selftest/` | 基础设施自检 | 测试基础设施节点 |
| `src/platoon/` | 实现 | 实现节点，按 issue |
| `tools/` | 可追溯性、CI 摘要 | 测试基础设施节点 |
| `.github/` | CI、模板 | 测试基础设施节点 / 协调者 |
| `spikes/` | 技术验证，不进产品 | 对应节点 |

## 契约速查

完整定义见 `tests/e2e/harness/harness.py`、`scripted_model.py`、`fake_llm.py`。

**任务状态**：`accepted` `running` `delivered` `succeeded` `failed` `cancelled` `degraded` `awaiting_human`；终态：`succeeded` `failed` `cancelled`。

**agent 状态**：`unconfigured` `standby` `active` `suspended` `exited`。

**监督状态**：`normal` `degraded` `awaiting_human`。

**错误代码**：`not_direct_subordinate` `kb_not_found` `kb_not_owner` `tool_not_allowed` `task_already_ended` `invalid_org_spec` `model_unavailable` `outside_workspace`。

**失败原因**：`budget_exhausted` `assignee_lost` `agent_suspended` `org_stopped` `invalid_output`，以及执行方交付失败时给出的原因文本。

**动作**：`delegate` `report` `deliver` `reject` `accept` `call_tool` `read_kb` `write_kb` `publish` `hang` `spend` `wait`。

**内置工具**：`read_file` `write_file` `run_tests`。

**观察事件**：`task_assigned` `task_delivered` `task_rejected` `task_failed` `task_cancelled` `instruction` `action_result`。

**一轮结束**：取到 `None`；执行完 `deliver` 或 `hang`；取到 `wait`。

**标准组织**（`mvp_org()`）：人类 → pm → {dev, qa}；dev 工具 `read_file` `write_file`；qa 工具 `read_file` `run_tests`；共享知识 `policy/code-style` = "PEP 8"（owner pm）；监督参数：心跳 0.5 s，打回上限 2，违规上限 2，无效输出上限 2；预算各 10000。

**"超过上限"**：上限为 2 时，第 3 次触发。

## 当前进度

| 指标 | 数值 |
| --- | --- |
| 功能点 | 69（MVP 35，V2 27，后续 7） |
| MVP 用例 | 111，覆盖 MVP 35/35 |
| 基础设施自检 | 36 个（35 passed, 1 skipped） |
| CI | 绿 |

## 术语表

| 术语 | 含义 |
| --- | --- |
| 组织声明 | 描述角色、汇报线、权限、预算、工作区的 YAML 文件，相当于"开公司" |
| 委派 | 把任务交给直接下级，同时转移责任 |
| 协作（V2） | 请别人帮忙，不转移责任 |
| 待验收 | 执行方已交付成功，等发起方验收 |
| 降级 / 等待人工 | 任务被打回超过上限，停止自动重试，等人处理 |
| 人工接管 | 人对等待中的任务选择：继续（附指示）、直接交付、取消 |
| 一轮 | agent 处理一个事件时连续执行的一组动作 |
| 脚本化模型 | 测试替身，直接给出动作 |
| 替身大模型 | 测试替身，以文本应答，走完整 agent 循环 |
| 工作区 / 工作副本 | 组织共用的代码仓库 / 每个 agent 自己的隔离副本 |
| 红灯证据 | 实现前用例失败的输出，证明这段实现有存在的理由 |
| 门槛 G0–G4 | 各阶段的完成条件，见 03-backlog.md |
