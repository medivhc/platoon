# P76 · harness / API 测试支撑去重

**分支**：`p76-harness-api-dedup`（基于 `origin/main@c906eb6`）
**日期**：2026-12-14

## 背景

`tests/e2e/harness/` 是 e2e 用例与被测系统之间唯一的接缝，`tests/support/` 则为 API、
CLI 与契约用例提供进程、HTTP 与文件工具。随着并行线增加，支撑层出现了几处逐字复制的
小逻辑：四个等待方法各自校验状态并处理“暂时查不到”，回放用例各自定义禁止模型，端口与
审批轮询也各有一份副本。P76 在不改变对外行为与 harness 契约的前提下收敛这些重复实现，
并补回归用例防止再次分叉。

## 目标

- 抽取 `OrgHarness` 重复的等待与状态校验逻辑。
- 收敛回放/对比用例重复的禁止模型替身。
- 合并 `tests/support` 内重复的端口与审批轮询工具。
- 用回归用例锁住共享实现及 harness 与 `platoon.errors` 的常量一致性。
- 全量测试、lint、类型检查、trace、文档计数、模块健康度与 CLI 示例检查全绿。
- 不直接修改或推送 `main`。

## 重构内容

| 位置 | 变化 | 外部行为 |
| --- | --- | --- |
| `tests/e2e/harness/harness.py` | 新增 `_wait_for` / `_require_known`，四个等待方法共用 | 状态错误仍在等待前立即失败；超时消息、返回结构与轮询退避不变 |
| `tests/e2e/harness/scripted_model.py` | 新增 `ForbiddenModel`，替代两份 `_ForbiddenModel` | 任何模型调用仍以含角色名的 `AssertionError` 失败 |
| `tests/support/http.py` | 从 `tests.support.cli` 重新导出 `free_port`，新增 `wait_for_approval` | 两个导入路径仍可用；审批轮询的 200 断言、token 透传与超时消息不变 |
| `tests/cli/test_cli_usage_examples.py` | 删除本地 `_free_port`，改用共享实现 | `serve` 示例仍用临时端口启动并探测 `/health` |
| `tests/e2e/test_rec_stability.py`、`tests/contract/test_http_api_contract.py` | 改用 harness 的 `ForbiddenModel` | 回放不触碰模型的断言不变 |
| `tests/cli/test_http_api.py`、`tests/contract/test_http_api_contract.py` | 改用共享 `wait_for_approval` | 审批等待行为与超时一致 |
| `src/platoon/httpapi.py` | 删除两个未使用的 `_http_views` 渲染导入 | HTTP 路由与响应不变，恢复 `ruff` 绿色 |

## 新增回归用例

`tests/harness_selftest/test_harness.py` 新增 9 条：

- `wait_child` 能按执行方找到子任务，并在状态字面量非法时立即失败；
- `wait_agent` / `wait_supervisor` 拒绝未定义状态，合法状态正常返回；
- `ForbiddenModel` 的报错包含角色名；
- harness 的状态集合、动作/工具词表、`ERR_*` 与 `REASON_*` 和 `platoon.errors` 逐项一致；
- `tests.support.cli` 与 `tests.support.http` 的 `free_port` 指向同一实现；
- `wait_for_approval` 会轮询到首个待审批项并透传 token，无待审批项时按超时报错。

## 验证

- `PYTHONPATH=src pytest tests -q`：`779 passed, 4 skipped`
- `ruff check .`
- `ruff format --check .`
- `mypy`
- `python tools/check_trace.py`
- `python tools/check_docs.py --verify-count`
- `python tools/check_health.py`
- `python tools/check_cli_examples.py`

## 非目标

- 不改变任务状态机、HTTP 路由、错误码、错误信封、录制格式或 CLI 行为。
- 不改变 harness 对外契约（`OrgHandle` / `PlatoonAPI` 的方法签名与返回结构）。
- 不升级版本号、不创建 tag、不直接修改或推送 `main`。
