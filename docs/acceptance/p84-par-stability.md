# P84 · 长稳回归与测试支撑去重验收记录（`p84-par-stability`）

- 分支：`p84-par-stability`（基于 `origin/main@b8d38b6`，不直接修改 `main`）
- 日期：2026-12-19
- 类型：并行线长稳回归 / 测试支撑审计 / 文档计数对齐（不改产品行为）
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`、`tests/harness_selftest/test_harness.py`

## 1. 长稳与断线恢复回归

`tests/e2e/test_rec_stability.py` 的
`test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` 从 20 轮
扩展到 **24 轮**完整「下发 → 委派 → 验收 → 交付」闭环：

- 24 个根任务各生成一个 dev 子任务，共 48 个任务；断言根任务 ID 唯一、父子任务全部
  `succeeded`、子任务 assignee 为 `dev`，组织监督者保持 `normal`。
- 将完整组织录制导出后，模拟生产端断连留下的半份 JSON 文件：`api.replay` 必须报
  `invalid_recording`，而不是 traceback 或 `replay_diverged`。
- 生产端重连后以临时文件 + 原子 `replace` 恢复完整录制，同一路径再次以
  `ForbiddenModel`（禁止调用真实模型）回放，48 个任务的快照与原始组织完全一致。
- 既有的并发回放隔离、回放/对比并发、截断文件拒绝与重连恢复用例保持不变。

## 2. 三支合并后的 `tests/support` 与 fixture / 导入审计

在 P82 / P82-i2 / P83 合并后的 `origin/main@b8d38b6` 上核查发现：

- `tests/support/cli.py` 存在重复定义：`process_env`、`cli_env`、`run_cli`、`free_port`
  各定义两次；`cli_env` 参数签名漂移；`project_version()` 引用未定义的 `root`；ruff 报
  F811 / F821。已将实现收敛为单一来源：
  - `free_port()` 只在 `cli.py` 定义，`tests/support/http.py` 复用同一对象，维持
    `http.free_port is cli.free_port` 自检。
  - `src_env` / `repo_env` 统一经 `env_with_pythonpath` 构造环境；`process_env` /
    `cli_env` 作为兼容别名保留。
  - `run_cli` 只保留带 `env_extra` 与 `cwd: Path | None` 的现代签名，继续合并
    `env_extra` 并把仓库 `src` 放入 `PYTHONPATH`。
  - `project_version()` 改用 `REPO / "pyproject.toml"`。
- `tests/cli/test_http_api.py` 移除未使用的 `tests.support.write_text` 导入，并把
  `_serve` 中的 `record_dir` 局部变量真正传给 `serve_org`。
- fixture 审计：`tests/` 下共 20 个 fixture 名称，两个 `conftest.py`
  （`tests/e2e/conftest.py`、`tests/contract/conftest.py`）的 fixture 名称互不重复，无重复
  fixture 定义。
- `ruff check .` 全仓通过（无 F401 失效导入、F811 重复定义、F821 未定义名字）。

## 3. 文档与计数对齐

- 当前真实基线为 `816 passed, 5 skipped`（821 collected）。P83 合入后增加 5 条测试但文档
  首次计数仍停留在 `811`，导致 `tools/check_docs.py --verify-count` 失败；本轮统一同步
  `README.md`、`docs/USER-GUIDE.md`、`docs/PLATFORMS.md`、`docs/ROADMAP.md` 与
  `CHANGELOG.md` 的当前基线为 `816 passed, 5 skipped`，历史验收记录与历史计数不改写。
- `docs/ROADMAP.md` 追加 P84 工作包小节；`README.md` 文档索引增加 P84 验收记录链接。

## 4. 验证结果（2026-12-19）

- `PYTHONPATH=src python -m pytest -q`：`816 passed, 5 skipped`
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过（62 source files）
- `python tools/check_trace.py`：功能点 89 个，MVP 覆盖 `51/51`
- `python tools/check_docs.py --verify-count`：通过（821 collected 与文档计数一致）
- `python tools/check_health.py`：通过

## 5. 结论与边界

长稳闭环回归扩展到 24 轮并覆盖断线截断/重连恢复，合并后测试支撑的重复定义、失效导入与
fixture 审计均清零，全量测试与文档、可追溯性、健康度、lint、类型检查全绿。本轮只调整
测试与文档，不改变任务状态机、调度、HTTP 路由、错误码、录制格式、依赖或版本号。
