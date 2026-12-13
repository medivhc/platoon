# P-iter(A) 主线回归与最小修复

> 分支：`p-next-regression`  
> 基线：`origin/main@0ad1bf8`（P75 重构与 P70 告警合入后）  
> 日期：2026-12-14  
> 环境：Linux x86_64；CPython 3.13.5；pytest 9.2.0

## 目标

以最新 `origin/main` 为基线复跑全量测试与 CLI 冒烟，确认合入后的真实状态；发现失败或
文档漂移时只做恢复行为所需的最小修复，并把命令与计数留作本轮证据。

## 回归结果（修复前）

| 检查 | 结果 |
| --- | --- |
| 全量 `pytest` | `3 failed, 738 passed, 4 skipped, 20 errors` |
| 失败 1 | `tests/cli/test_http_api.py` 的 `_serve` 引用未定义的 `record_dir`，20 个 HTTP 用例在 setup 阶段报 `NameError` |
| 失败 2 | `tests/release/test_install_release.py` 要求 `CHANGELOG.md` 链接 `docs/release-notes/v1.2.1.md`，实际缺失 |
| 失败 3 | `tests/tools/test_check_docs.py` 当前基线计数不一致：`CHANGELOG.md` 为 739，其余为 749 |
| 失败 4 | `tests/tools/test_check_health.py` 报告 `httpapi.py: 1037 行（上限 1000）` |
| `ruff check` | 3 处 `F811` 重复导入，位于 `test_cli_exit_contract.py` 与 `test_cli_members.py` |

## 最小修复

1. **HTTP 夹具恢复**：`tests/cli/test_http_api.py` 的 `_serve` 恢复
   `record_dir = tmp_path / "recordings"`，与成员审批夹具保持一致；不改任何断言。
2. **文档入口与计数**：`CHANGELOG.md` 的 v1.2.1 段落补上发布说明链接，并把当前基线从
   739 / 749 统一为实际收集结果 `761 passed, 4 skipped`；README、用户指南、路线图、
   发布检查清单与 v1.2.1 发布说明同步。
3. **模块健康度**：把 `_metric_label`、`_render_prometheus`、`_render_dashboard_page`
   从 `httpapi.py` 原样移到 `src/platoon/metrics_render.py`，`httpapi.py` 只保留路由、
   鉴权与错误信封，并改为导入 `render_prometheus` / `render_dashboard_page`。
   `httpapi.py` 由 1037 行降到 790 行，最大模块变为 `org.py`（855 行）。
4. **Lint 恢复**：删除两个测试模块中重复导入的 `assert_no_traceback` / `write_spec`。

以上改动不改变 HTTP 路由、指标字段、Prometheus 文本、面板 HTML、任务状态机、错误码或
CLI 行为。

## 修复后证据

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 全量测试 | `PYTHONPATH=src python -m pytest -q` | `761 passed, 4 skipped`（88.15s） |
| Lint | `ruff check src tests` | 通过 |
| 格式 | `ruff format --check src tests` | 143 个文件已格式化 |
| 类型 | `mypy` | 通过，59 个源文件 |
| 可追溯性 | `python tools/check_trace.py` | 87 个功能点，MVP 51/51 |
| 文档一致性 | `python tools/check_docs.py --verify-count` | 通过，`761 passed / 4 skipped` |
| CLI 示例 | `python tools/check_cli_examples.py` | 17 个子命令、32 条子命令示例、8 条顶层示例 |
| 版本一致性 | `python tools/check_version.py` | `version: 1.2.1`，三处一致 |
| 模块健康度 | `python tools/check_health.py` | 43 个模块，最大 `org.py`（855 行） |

跳过项：3 条 Windows / PowerShell 专用脚本用例与 1 条 `platoon.api` 已存在的 harness 自检。

## CLI 冒烟

命令：

```bash
PYTHONPATH=src python scripts/smoke_e2e.py --source --json
```

结果摘要：

```json
{
  "ok": true,
  "version": "1.2.1",
  "phases": [
    {"name": "init", "ok": true, "detail": "version=1.2.1；org=demo；roles=pm/dev/qa"},
    {"name": "turn", "ok": true, "detail": "scripted 回合=10；roles=pm/dev/qa；录制=run.json"},
    {"name": "task", "ok": true, "detail": "t1=succeeded；children=['t2', 't3']"},
    {"name": "replay", "ok": true, "detail": "verified=true；model_calls=10；tasks=[t1]"}
  ]
}
```

`init → turn → task → replay` 四个阶段全部通过，回放校验 `verified: true`。

## 已知边界

- 本轮只恢复最新 `main` 的测试与文档一致性，不新增产品能力，也不升级版本号。
- 模块拆分不改变渲染内容；Prometheus 与面板仍由 HTTP 用例覆盖。
- 不验证真实大模型、外部网络、Windows 整机或工作区工具链。
- 不创建 tag，不直接修改或推送 `main`。

## 结论

最新 `origin/main` 在全量测试、静态检查与 CLI 冒烟上已恢复绿色；本轮改动集中在测试夹具、
文档计数、模块拆分与重复导入，属于可独立回滚的最小修复。
