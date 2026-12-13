# P76 GA 后运维深化：告警阈值与审批 UX

> 分支：`p76-ops-ux`  
> 基线：`origin/main@c906eb6`（P71 并发边界合入后）  
> 日期：2026-12-14  
> 版本：v1.2.1（不升级版本号）

## 目标

1. 把 P70 告警判定里的警告 / 严重两级阈值真正落到 JSON、Prometheus 文本与浏览器面板。
2. 打磨成员审批 UX：`platoon approvals` 的人类可读输出与 `/dashboard` 待审批表直接给出
   可执行的下一步，并保留 `--json` 与 HTTP 字段兼容。
3. 定稿 v1.2.1 CHANGELOG 与 release notes，纳入 P71 / P75 / P-iter A / P76 的真实状态。
4. 清理并行合并遗留的重复渲染模块与未使用导入，恢复 `ruff` 与模块健康度检查绿色。

## 交付内容

### 告警两级阈值（F-COMM-006）

- `GET /metrics` 的每条告警新增 `warning_threshold` 与 `critical_threshold`；
  `threshold` 仍表示本次判定命中的阈值，未触发时等于警告阈值。
- Prometheus 文本新增 `platoon_alert_warning_threshold` 与
  `platoon_alert_critical_threshold`，与 `platoon_alert_firing` / `platoon_alert_value` /
  `platoon_alert_threshold` 并列。
- `/dashboard` 的告警表用“警告 / 严重”一列同时展示两级阈值。
- 失败率在终态样本少于 5 个时仍只展示比例、不升级；告警摘要仍不包含任务目标、交付物、
  模型上下文或审批详细原因。
- 场景：`docs/specs/alert-scenarios.md` F-COMM-006-a / b / f。

### 成员审批 UX（F-CLI-011 / F-COMM-004）

- `platoon approvals` 不带 `--json` 时输出：
  - 任务数量、任务 ID、状态、打回次数与原因摘要；
  - `continue（需要 payload）` / `deliver（需要 payload）` / `cancel` 可选决策；
  - 可直接复制执行的 `platoon takeover <id> ...` 命令；
  - `--as <成员>` 归因提示与 `--json` 说明。
- `/dashboard` 待审批表新增“下一步”列，展示 `platoon takeover <id> continue|deliver|cancel`。
- `--json` 与 `GET /approvals` 的既有字段保持不变；面板继续转义任务 ID 与原因。
- 场景：`docs/specs/cli-scenarios.md` F-CLI-011-h。

### 发布定稿与清理

- `CHANGELOG.md` 的 v1.2.1 段落补入 P76 告警阈值、审批 UX 与渲染模块合并。
- `docs/release-notes/v1.2.1.md` 更新发布分支、亮点、最小告警示例与升级说明，
  纳入 P71 / P75 / P-iter A 的真实状态。
- 删除并行合并遗留的 `src/platoon/_http_views.py`，统一由 `metrics_render.py` 渲染，
  清理 `httpapi.py` 未使用导入。

## 验证结果

| 检查 | 结果 |
| --- | --- |
| `pytest -q` | `771 passed, 4 skipped` |
| `ruff check src tests` | 通过 |
| `ruff format --check src tests` | 通过 |
| `mypy` | 通过 |
| `tools/check_trace.py` | 87 个功能点，MVP 覆盖 51/51 |
| `tools/check_version.py` | `version: 1.2.1` |
| `tools/check_docs.py --verify-count` | 通过，`771 passed / 4 skipped` |
| `tools/check_cli_examples.py` | 通过，17 个子命令 |
| `tools/check_health.py` | 通过，最大模块低于 1000 行 |
| `scripts/smoke_e2e.py --source --json` | `init → turn → task → replay` 全通过 |

跳过项：3 条 Windows / PowerShell 专用脚本用例与 1 条 `platoon.api` 已存在的 harness 自检。

## 已知边界

- 两级阈值仍是固定值，`/metrics` 不接受查询参数调整；需要更保守或更宽松时请在采集侧覆盖。
- 告警仍是瞬时判定，不保存历史，也不负责持续时长、抑制或通知。
- `platoon approvals` 的人类可读输出不保证向后兼容；需要稳定机器格式的脚本请使用 `--json`。
- 本轮不升级版本号、不创建 tag、不直接修改或推送 `main`。

## 非目标

- 不改变任务状态机、HTTP 路由、错误码、成员权限矩阵或录制格式。
- 不引入时序数据库、告警引擎、通知渠道或可配置阈值。
- 不验证真实大模型、外部网络或 Windows 整机。
