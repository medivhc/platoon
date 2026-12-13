# P60 发布后复核与审批闭环

- 分支：`p60-post-release`
- 基线：`origin/main@7b586ec`（P59 v1.2.0 正式发布已合入）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.13.5；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。v1.2.0 发布物与版本号一致；P57 说明中保留的审批 UX 缺口已补齐，
  全量 `600 passed, 4 skipped`。

## 1. 发布物与版本号复核

| 检查项 | 结果 |
| --- | --- |
| `pyproject.toml` | `version = "1.2.0"` |
| `platoon --version` | `platoon 1.2.0` |
| `python -m platoon --version` | `platoon 1.2.0` |
| `src/platoon/__init__.py` | `__version__ = "1.2.0"` |
| `CHANGELOG.md` | 最新正式版本标题为 `[1.2.0] - 2026-12-13` |
| `tools/check_version.py` | `version: 1.2.0`，三处来源一致 |
| `docs/release-notes/v1.2.0.md` | 存在，版本、安装、质量门槛与已知边界完整 |
| README / 用户指南 | 状态为 1.2.0，安装示例与 `--version` 输出一致 |

构建与干净安装复核：

```text
$ python -m build
Successfully built platoon-1.2.0.tar.gz and platoon-1.2.0-py3-none-any.whl

$ python scripts/verify_artifact.py --artifact dist/platoon-1.2.0.tar.gz --sha256 <sha> --json
ok: true，8/8 检查通过

$ python scripts/verify_release.py --json
{"ok": true, "version": "1.2.0", ... 5/5 检查通过}
console-entry / module-entry 均为 platoon 1.2.0，安装后 run → replay 成功
```

未发现版本号或发布记录偏差，本轮不需要为提高版本号而改元数据。

## 2. 关闭的审批 UX 缺口

P57 的验收记录在兼容性中写明“未新增 HTTP 审批路由，审批仍通过 CLI 或 `Org` API 完成”，
并把“新增 HTTP 审批路由”列为非目标；P58 的遗留项也记录了同一缺口。此外 `run --wait`
超时提示只给任务 ID，非交互场景难以判断优先级。P60 关闭以下四项：

| 缺口 | 修复 |
| --- | --- |
| 程序化调用方看不到待审批任务 | 新增 `GET /approvals`，返回 `{"org", "total", "approvals": [...]}`，每项带 `reason` 与 `actions` |
| 程序化调用方不能接管 | 新增 `POST /approvals/<id>/takeover`，接收 `{"decision", "payload"}`，校验后调用 `Org.takeover` |
| 轮询任务的客户端看不到下一步 | `GET /tasks/<id>` 在 `awaiting_human` 时附带 `approval: {"reason", "actions"}` |
| 非交互超时提示不可执行 | `approval_required` 提示补充首个任务的原因，并同时指向 `takeover` 与 HTTP `/approvals` |

### 2.1 `GET /approvals`

```json
{
  "org": "approval-demo",
  "total": 1,
  "approvals": [
    {
      "id": "t2",
      "state": "awaiting_human",
      "reason": "连续打回 3 次（上限 2），最近一次：第三次仍不行",
      "actions": [
        {"decision": "continue", "requires_payload": true, "description": "给出指示后继续"},
        {"decision": "deliver", "requires_payload": true, "description": "直接交付人工结果"},
        {"decision": "cancel", "requires_payload": false, "description": "取消该任务"}
      ]
    }
  ]
}
```

### 2.2 `POST /approvals/<id>/takeover`

- 合法请求返回 `200` 与接管后的任务快照，任务按决策进入 `running` / `succeeded` /
  `cancelled`。
- `decision` 非法、`continue` / `deliver` 缺少 payload、`continue` 的 payload 不是字符串时
  返回 `400 invalid_request`，任务状态不变。
- 任务不在 `awaiting_human` 返回 `400 invalid_state`；未知任务返回 `404 unknown_task`。
- `GET /approvals` 返回 `405 method_not_allowed` + `Allow: GET`；对 takeover 路径发 GET
  返回 `405` + `Allow: POST`；缺少令牌返回 `401 unauthorized`。
- 错误响应沿用 P57 的统一信封：`error` / `reason` / `status` / `hint`，并带
  `Cache-Control: no-store`。

### 2.3 超时提示

```text
approval_required: 1 个任务正在等待人工审批（t2）；原因：连续打回 2 次（上限 1），最近一次：第二次不接受。用 takeover t2 continue|deliver|cancel 处理，或运行 approvals 查看列表 / GET /approvals 查询。
```

提示仍在 stderr，退出码仍为 `3`，录制照常导出。

## 3. TDD 与回归

先补用例并确认红灯：

```text
$ git checkout -- src && pytest tests/cli/test_http_api.py -k "approvals_endpoint or takeover_endpoint"
2 failed
# GET /approvals 在旧实现返回 404，证明用例先于实现失败
```

再恢复实现并跑通：

```text
$ pytest tests -q
600 passed, 4 skipped in 53.87s
```

新增/更新的守护用例：

- `tests/cli/test_http_api.py::test_F_COMM_004_approvals_endpoint_lists_waiting_tasks`：
  列表形状、`reason`、三种 `actions` 与 `requires_payload`、任务轮询附带 `approval`。
- `tests/cli/test_http_api.py::test_F_COMM_004_takeover_endpoint_validates_and_completes`：
  方法不允许、鉴权、非法决策、缺失/错误 payload、未知任务、非审批任务、成功交付与列表清空。
- `tests/cli/test_cli.py::test_run_announces_when_a_task_needs_human_approval`：
  超时提示包含原因与既有 takeover 指引。

## 4. 静态与文档门槛

```text
ruff check src tests tools scripts                All checks passed
ruff format --check src tests tools scripts       通过
mypy src/platoon                                  Success: no issues found
python tools/check_trace.py                       功能点 84 / MVP 50 / 覆盖 50/50
python tools/check_version.py                     version: 1.2.0
python tools/check_docs.py --verify-count         文档一致性通过：600 passed / 4 skipped
python tools/check_cli_examples.py                通过
```

同步文档：`FEATURES.md`（F-SUP-003 / F-COMM-004）、`docs/specs/mvp-scenarios.md`
（F-SUP-003-f / g）、`docs/USER-GUIDE.md` 8.2、`README.md`、`CHANGELOG.md` 与
`docs/ROADMAP.md`。

## 5. 兼容性与边界

- 新增 HTTP 路由与任务快照的 `approval` 字段都是增量；既有 `error` / `reason` 字段、
  错误码字符串、CLI 退出码、任务状态机与录制格式不变。
- HTTP 审批仍使用共享令牌与默认人类视角；按成员身份鉴权仍在路线图上。
- 本分支不修改 `main`、不创建 tag；发布动作由协调者执行。
