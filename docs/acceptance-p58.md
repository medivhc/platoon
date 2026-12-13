# P58 v1.2.0 发布候选产品验收

- 分支：`p58-rc-acceptance`
- 基线：`origin/main@05a131a`（已合入 P57 / P33 / P32）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.12.11；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。审批 UX 的下一步指引、HTTP 错误语义、版本与发布记录三方面均符合
  v1.2.0 承诺；全量 `589 passed, 4 skipped`，静态检查与文档检查全绿。
- 验收记录：本文；相关发布说明见
  [`docs/release-notes/v1.2.0.md`](release-notes/v1.2.0.md)。

## 1. 验收范围

1. **审批 UX 流程**：`Org.approvals()` 的动作字段、交互式 `approvals` 的空态与提示、
   `--wait` 超时时的待审批任务提示，人能否按提示完成任务接管。
2. **API 错误语义**：错误信封字段、稳定错误码、HTTP 状态码与响应头，以及未捕获异常
   是否泄露细节。
3. **版本与发布记录**：三处版本号、CHANGELOG、release notes、用户指南错误码表与
   README/功能点计数是否一致。
4. 修复验收中发现的问题，并保证全量回归、lint、格式、类型与文档检查全绿。

## 2. 审批 UX 验收

### 2.1 待审批任务带下一步动作

构造“连续打回 3 次”的组织，进入交互式 shell 执行 `approvals`，输出包含 `reason` 与
`actions`：

```text
- id: t2
  state: awaiting_human
  rejections: 3
  reason: 连续打回 3 次（上限 2），最近一次：第三次仍不行
  actions:
  - decision: continue
    requires_payload: true
    description: 给出指示后继续
  - decision: deliver
    requires_payload: true
    description: 直接交付人工结果
  - decision: cancel
    requires_payload: false
    description: 取消该任务
提示：用 takeover <id> continue|deliver|cancel 处理；多个任务可先按 reason 判断优先级。
```

按提示执行 `takeover t2 deliver '{"artifact":"human-login.py"}'` 后，`task t2` 变为
`succeeded`，`result.value` 为人工交付内容。说明动作描述与实际决策语义一致。

### 2.2 空态提示

没有待审批任务时，`approvals` 明确输出：

```text
没有等待人工审批的任务。
```

不再出现“空列表没有任何解释”的情况。

### 2.3 `--wait` 超时提示

根任务仍在运行、子任务 `t2` 已进入 `awaiting_human` 时，`run --wait` 超时输出：

```text
approval_required: 1 个任务正在等待人工审批（t2）；在交互式 shell 中运行 approvals 查看，再用 takeover t2 continue|deliver|cancel（其他任务同理）。
timeout: 任务 t1 未在 8.0s 内进入 ['succeeded']
提示：增大 `--wait`，或用 `--wait-state` 选择更早的状态；已请求的录制仍会导出。
```

数量、任务 ID 与接管命令均正确，用户无需额外查询即可继续。

## 3. API 错误语义验收

启动 `platoon serve --token ...` 后逐项请求，错误响应统一为
`error` / `reason` / `status` / `hint`，并带 `Cache-Control: no-store`：

| 场景 | 状态 | `error` | 关键响应头 |
| --- | --- | --- | --- |
| 缺少令牌 | `401` | `unauthorized` | `WWW-Authenticate: Bearer` |
| 未知路由 `/nope` | `404` | `not_found` | — |
| `GET /tasks` | `405` | `method_not_allowed` | `Allow: POST` |
| `POST /members` | `405` | `method_not_allowed` | `Allow: GET` |
| 非法 JSON 请求体 | `400` | `invalid_request` | — |
| 未知任务 `/tasks/t999` | `404` | `not_found` | — |

示例（`GET /tasks`）：

```json
{
  "error": "method_not_allowed",
  "reason": "GET 不支持该路径；请改用 POST",
  "status": 405,
  "hint": "该路径存在但不支持当前 HTTP 方法；按响应 `Allow` 头改用 GET 或 POST。"
}
```

`tests/cli/test_http_api.py` 另覆盖未捕获异常：返回 `500` / `internal_error`，
响应体不含 traceback；`error` / `reason` 字段保持向后兼容。

## 4. 版本与发布记录验收

| 检查项 | 结果 |
| --- | --- |
| `pyproject.toml` / `src/platoon/__init__.py` / CHANGELOG | 均为 `1.2.0`，`tools/check_version.py` 通过 |
| `docs/release-notes/v1.2.0.md` | 存在，动作、错误语义与发布步骤齐全 |
| CHANGELOG `[1.2.0]` | 日期 `2026-12-13`，P57 三条新增条目完整 |
| 用户指南 6.6 错误码表 | 已补 `internal_error` / `method_not_allowed`，与 `platoon errors` 的 35 项一致 |
| README / 用户指南计数 | `589 passed, 4 skipped`；MVP `50/50`（功能点 84） |

## 5. 验收中发现并修复的问题

合入 P57 后，`main` 同时包含 P33 的错误码目录重构，二者在错误目录与退出码导出上出现
语义回归：

| 问题 | 影响 | 修复 |
| --- | --- | --- |
| `cli_common` 的退出码 re-export 在 P33 中删除，P57 的测试与调用仍依赖 | 8 个测试模块收集失败，`pytest` 无法启动 | 在 `cli_common` 重新导出 `EXIT_OK` / `EXIT_LOCAL_ERROR` / `EXIT_CONTRACT_ERROR` / `EXIT_TIMEOUT` / `EXIT_INTERRUPTED`，保持既有导入路径兼容 |
| P57 新增的 `method_not_allowed` / `internal_error` 未登记进 `ERROR_CATALOG` | 目录派生的 HTTP 映射会把两者回落为 `400`，与 `405` / `500` 承诺不符 | 在目录的 `channel` 分类登记两个错误码及其状态码，`httpapi` 恢复为目录派生映射 |
| `httpapi` 合并时保留了手工状态映射与多余导入 | 与 P33“目录是唯一来源”的契约冲突，新增错误码会再次漂移 | 删除手工映射与未使用导入，统一由 `ERROR_CATALOG` 派生 |
| README / 用户指南仍为 `564 passed`、MVP `49/49`、功能点 83 | 文档计数与实际回归不符 | 同步为 `589 passed, 4 skipped`、MVP `50/50`、功能点 84 |
| 用户指南 6.6 缺两个新错误码行 | 目录、映射、文档三方一致性测试失败 | 补齐 `internal_error` / `method_not_allowed` 两行 |

这些修复都保持外部契约不变：错误码字符串、`error` / `reason` 字段、审批决策语义和录制
格式均未改变。

## 6. 回归与静态检查

```text
python -m pytest tests -q                         589 passed, 4 skipped
ruff check src tests tools scripts                All checks passed
ruff format --check src tests tools scripts       131 files already formatted
mypy src/platoon                                  Success: no issues found in 34 source files
python tools/check_trace.py                       功能点 84 / MVP 50 / 覆盖 50/50
python tools/check_version.py                     version: 1.2.0
python tools/check_docs.py --verify-count         文档一致性通过：589 passed / 4 skipped
python tools/check_cli_examples.py                CLI 示例检查通过：15 个子命令
```

跳过项为 3 个 Windows + PowerShell 专用脚本用例和 1 个 `platoon.api` 已存在的自检，
与 v1.1.0 基线一致。

## 7. 遗留与建议

- `docs/acceptance/p33-cli-contract.md` 的“33 个错误码”是 P33 当时的记录；v1.2.0 目录
  已增至 35 个（P57 新增两个 `channel` 码），该文档仅追加说明，不改写历史结论。
- v1.2.0 仍不包含真实模型适配器、Zenoh 通信层与 HTTP 审批路由，这些属于后续版本范围。
- 建议协调者在合入本分支后再创建 `v1.2.0` tag；本分支不直接修改 `main`，也不创建 tag。
