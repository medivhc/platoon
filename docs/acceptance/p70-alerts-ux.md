# P70 指标告警与成员身份接管验收

> 分支：`p70-alerts-ux`  
> 基线：`origin/main@e59a77f`  
> 日期：2026-12-14  
> 版本：v1.2.1

## 目标

1. 在 P64 监控指标与面板之上，补齐可被运维直接消费的固定阈值告警，并把阈值与排查
   顺序写进 `docs/OPS.md`。
2. 让 HTTP 与远程 CLI 的人工接管可以声明具体组织成员，按成员校验权限并写入审计，
   同时保持省略身份时的默认 owner 行为兼容。
3. 修复 P69 测试支撑去重合并后遗留的导入与子进程参数问题，恢复全量用例可运行。
4. 发布 v1.2.1，同步版本、CHANGELOG、发布说明、README 与验收记录。

## 交付内容

### 指标告警（F-COMM-006）

- 新增 `src/platoon/alerts.py`：固定阈值表、瞬时判定、失败率最小样本量与稳定摘要。
- `Org.metrics()` 新增顶层 `alerts`，包含 `status`、`firing` 与逐条 `items`；每条提供
  `name`、`status`、`severity`、`value`、`threshold`、`summary` 与 `runbook`。
- `GET /metrics?format=prometheus` 新增 `platoon_alerts_firing`、`platoon_alert_firing`、
  `platoon_alert_value`、`platoon_alert_threshold`。
- `GET /dashboard` 新增“告警”区块；没有触发时显示“当前没有触发告警”。
- `docs/OPS.md` 第 2.6 节记录阈值、语义、Prometheus 持续时长边界与三个排查入口；
  第 4 节与第 5 节同步告警建议与面板布局。

阈值：

| 告警 | 警告 | 严重 | 备注 |
| --- | ---: | ---: | --- |
| `approval_backlog` | ≥ 1 | ≥ 5 | 与 `/approvals` 总数一致 |
| `budget_utilization` | ≥ 0.9 | ≥ 1.0 | `used / limit`，不是单项 `spend` |
| `task_failure_ratio` | ≥ 0.2 | ≥ 0.5 | 终态样本少于 5 个时不升级 |

### 成员身份接管（F-COMM-004 / F-CLI-011）

- `POST /approvals/<id>/takeover` 接受可选 `actor`；非字符串或空串返回
  `400 invalid_request`，未定义成员返回 `404 member_not_found`，越权成员返回
  `403 permission_denied`，任务状态不变并写入拒绝审计。
- `platoon takeover ... --as <member>` 把成员名放进请求体；省略时服务端继续使用默认
  owner，旧客户端与脚本行为不变。
- 成功接管写入 `members.audit.jsonl`，`actor` 为实际执行成员。

### 测试支撑修复

- 恢复 `tests/support` 的共享导出与 `tests.support.http` 调用点，修复
  `tests/cli/test_http_api.py` 的导入和 `Popen` 非法参数。
- 补齐成员、错误旅程、边界契约与发布用例中缺失的导入。
- 对外行为不变；修复后全量用例恢复可运行。

## 场景与用例

- `docs/specs/alert-scenarios.md`：F-COMM-006-a ～ e。
- `docs/specs/http-approval-scenarios.md`：F-COMM-004-f ～ g。
- `docs/specs/cli-scenarios.md`：F-CLI-011-g。
- 单元测试：`tests/unit/test_alerts.py`。
- e2e：`tests/e2e/test_monitoring.py`。
- HTTP：`tests/cli/test_http_api.py` 的告警与 `actor` 用例。
- CLI：`tests/cli/test_cli_remote_approval.py` 的 `--as` 与成员错误用例。

## 验证结果

| 检查 | 结果 |
| --- | --- |
| `pytest` | `757 passed, 4 skipped` |
| `ruff check src tests` | 通过 |
| `ruff format --check src tests` | 通过 |
| `mypy` | 通过（53 个源文件） |
| `tools/check_trace.py` | 87 个功能点，MVP 51，覆盖 51/51 |
| `tools/check_version.py` | `version: 1.2.1`，三处一致 |
| `tools/check_docs.py --verify-count` | 通过，计数 757/4 |
| `tools/check_cli_examples.py` | 通过，17 个子命令 |

跳过项：3 条 Windows/PowerShell 专用用例与 1 条 `platoon.api` 已存在的 harness 自检。

## 已知边界

- 内置告警只做瞬时判定，不保存历史，也不负责持续时长、抑制或通知；这些由外部
  Prometheus / Alertmanager 负责。
- 阈值固定，`/metrics` 不接受查询参数调整；需要覆盖时请在采集侧改表达式。
- 失败率终态样本少于 5 个时保持正常，可能延迟发现极小样本组织的失败。
- 跨平台证据仍以 Linux 为主，Windows / Termux 边界沿用 `docs/PLATFORMS.md`。

## 非目标

- 不改变任务状态机、录制格式、既有错误码语义或成员权限矩阵。
- 不引入时序数据库、告警引擎或通知渠道。
- 不验证真实大模型、外部网络或工作区工具链。
- 不创建 tag，不直接修改 `main`。
