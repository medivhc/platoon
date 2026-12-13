# P57 审批 UX、API 错误语义与 v1.2.0 发布候选

> 分支：`p57-approval-api-rc`
> 基线：`main@6542e1b`（P56 已合入）
> 日期：2026-12-13
> 版本：`1.2.0` 发布候选

## 目标

1. 完善人工审批 UX：让 CLI 与程序化调用方都能直接看到“下一步做什么”。
2. 统一 CLI 与 HTTP 的错误语义：同一错误码给出同一份可执行建议，HTTP 增加稳定状态码。
3. 把增量定稿为 v1.2.0 发布候选，并完成全量回归与文档同步。

## 变更

### 审批 UX

- `Org.approvals()` 每项新增 `actions`：

  ```json
  [
    {"decision": "continue", "requires_payload": true, "description": "给出指示后继续"},
    {"decision": "deliver", "requires_payload": true, "description": "直接交付人工结果"},
    {"decision": "cancel", "requires_payload": false, "description": "取消该任务"}
  ]
  ```

  该字段与既有 `reason` 并存，快照仍是独立副本，调用方修改不会影响组织状态。
- 交互式 shell `approvals`：
  - 有待审批任务：输出任务列表后追加
    `提示：用 takeover <id> continue|deliver|cancel 处理；多个任务可先按 reason 判断优先级。`
  - 无待审批任务：明确输出 `没有等待人工审批的任务。`
  - `--json` 行为保持不变，只在 stdout 输出数组。
- `--wait` 超时的 `approval_required` 提示改为给出等待数量与最多三个任务 ID：
  `approval_required: 2 个任务正在等待人工审批（t2、t3）；…`

### API 错误语义

- 新增 `src/platoon/error_hints.py`：错误码到建议的映射与上下文推断从 `cli_common` 抽出，
  CLI 与 HTTP 共用；`platoon.cli._ERROR_HINTS` 仍可导入，保持向后兼容。
- HTTP 错误信封：

  ```json
  {"error": "method_not_allowed", "reason": "GET 不支持该路径；请改用 POST", "status": 405, "hint": "…"}
  ```

  - 保留 `error` / `reason`，新增 `status` / `hint`；`location` 字段（如有）继续保留。
  - `401` 附 `WWW-Authenticate: Bearer`。
  - `405` 附 `Allow` 头，并区分“路径存在但方法不对”与未知路由 `404`。
  - 所有错误响应附 `Cache-Control: no-store`。
- 新增稳定错误码：
  - `method_not_allowed`：如 `GET /tasks`、`POST /members`、`GET /invitations/<token>/accept`。
  - `internal_error`：未捕获异常统一为 `500`，服务端记录日志，响应不包含 traceback。

### 发布候选

- `pyproject.toml`、`src/platoon/__init__.py`、`CHANGELOG.md` 三处版本统一为 `1.2.0`。
- 新增 `docs/release-notes/v1.2.0.md`。
- 同步 README、用户指南、快速上手、发布工程、路线图与测试计数。
- 发布测试改为从 `EXPECTED_VERSION` 读取 release notes 路径，降低后续版本升级的重复改动。

## 验证

### 全量回归

```text
pytest tests -q
564 passed, 4 skipped in 45.17s
```

跳过项：

- 3 条 Windows + PowerShell 专用用例（Linux 由用户旅程用例覆盖）。
- 1 条 `platoon.api` 已存在的自检。

### 新增/更新的守护用例

- `tests/e2e/test_sup.py`：审批快照包含 `actions`，且 `continue` / `deliver` 需要 payload、
  `cancel` 不需要。
- `tests/cli/test_cli.py`：`approvals` 人类可读模式追加 takeover 提示；空列表输出明确说明。
- `tests/cli/test_http_api.py`：
  - 错误信封包含 `status` 与 `hint`，`401` 带 `WWW-Authenticate: Bearer`；
  - `405` 与 `404` 区分，`Allow` 头正确；
  - 错误响应带 `Cache-Control: no-store`；
  - 未捕获异常返回 `500 internal_error`，响应不含异常消息或 traceback。
- `tests/unit/test_replay_stability.py`：临时目录清理用例改用隔离的 `tempfile.tempdir`，
  避免共享 `/tmp` 下并发回放目录导致误报。

### 静态与文档门槛

```text
ruff check src tests                   通过
ruff format --check src tests          通过
mypy                                   Success: no issues found in 48 source files
python tools/check_trace.py            功能点 83 个，MVP 49 个；覆盖 49/49
python tools/check_version.py          version: 1.2.0
python tools/check_docs.py --verify-count  通过
python tools/check_cli_examples.py     14 个子命令，24 条子命令示例，5 条顶层示例
```

### 发布演练

```text
python scripts/rehearse_release.py --profile full
12/12 通过：version / trace / lint / format / types / tests /
            build / artifact / wheel / smoke / install / e2e
```

- 构建产物为 `dist/platoon-1.2.0.tar.gz` 与 `dist/platoon-1.2.0-py3-none-any.whl`。
- `artifact` 步骤校验 sdist 完整性、顶层布局与四处版本一致。
- `wheel` 在干净 venv 安装并完成 `run → replay`。
- `install.sh` smoke 4/4，`e2e_release.py` 通过。

## 兼容性

- 既有错误码字符串、CLI 退出码、任务状态机、审批决策语义与录制格式不变。
- HTTP 旧客户端只读 `error` / `reason` 仍可工作；新增字段为增量。
- `approvals()` 新增 `actions` 字段；依赖精确字段集合的调用方需允许额外键。
- 未新增 HTTP 审批路由，审批仍通过 CLI 或 `Org` API 完成。

## 结论

P57 的两项产品改进与 v1.2.0 发布候选准备均已完成并通过门槛。建议由协调者验收后
创建 `v1.2.0` tag 并执行发布检查清单；本轮不直接修改 `main`、不创建 tag。
