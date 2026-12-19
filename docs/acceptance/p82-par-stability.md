# P82 · 长稳回归与测试支撑修复验收记录（`p82-par-stability`）

- 分支：`p82-par-stability`（基于 `origin/main@b396c6a`，不直接修改 `main`）
- 日期：2026-12-19
- 类型：并行线验收 / 文档 / 长稳迭代（不改产品行为）
- 测试：`tests/e2e/test_rec_stability.py`、`tests/harness_selftest/test_harness.py`

## 背景与恢复的问题

舰队停摆约 5 天后在最新 `origin/main` 上复跑巡检，发现 P70 squash merge 在合并
`tests/support` 与 HTTP 测试时留下了冲突残留：`tests/support/http.py` 从
`tests/support/cli.py` 导入不存在的 `free_port`，`run_cli` 引用了未定义的 `env_extra`，
`tests/cli/test_http_api.py` 缺少 `threading` / `wait_for_approval` 导入且 `_serve`
引用了不存在的 `record_dir`。基线全量测试因此出现 20 个 collection error 与 21 个
fixture 错误。P82 先恢复测试支撑，再补充长稳回归与文档计数对齐。

## 交付内容

1. **测试支撑恢复**
   - `tests/support/cli.py` 重新提供唯一的 `free_port()` 实现，`run_cli` 恢复
     `env_extra` 参数并把附加环境变量合并进 `src_env`。
   - `tests/support/http.py` 只从 `cli` 复用 `free_port`，移除重复实现。
   - `tests/cli/test_http_api.py` 补齐 `threading`、`wait_for_approval` 导入与
     `record_dir=tmp_path / "recordings"`。
   - `tests/harness_selftest/test_harness.py` 新增自检，守卫 `run_cli` 转发
     `env_extra` 且把仓库 `src` 放进 `PYTHONPATH`。
2. **长稳回归**
   - `tests/e2e/test_rec_stability.py` 新增
     `test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable`：
     同一组织连续 20 轮「下发 → 委派 → 验收 → 交付」，校验任务 ID 唯一、父子任务
     全部成功、监督者保持 normal，导出录制后以禁止调用模型的方式确定性回放且任务快照
     一致。
3. **I2 跨仓用例清理**
   - `tests/e2e/test_integration_crosscheck.py` 修复 ruff / format 问题；
     tracekit 可执行文件支持 `PLATOON_TRACEKIT_BIN`、`PATH` 与仓库默认路径探测，
     缺失时按文件顶部约定跳过，不再把本机绝对路径写死为必然失败。
4. **文档与验收**
   - 新增本验收记录，并在 `docs/ROADMAP.md` 追加 P82 小节。
   - 同步 `README.md`、`docs/USER-GUIDE.md`、`docs/ROADMAP.md`、`CHANGELOG.md`
     当前基线测试计数。

## 验证结果

- `pytest -q`：`810 passed, 4 skipped`
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过
- `python tools/check_trace.py`：功能点 89 个，MVP 覆盖 `51/51`
- `python tools/check_docs.py --verify-count`：通过，计数与收集用例一致
- `python tools/check_health.py`：通过

## 结论

最新 `origin/main` 的测试支撑合并回归已修复，长稳闭环与跨仓用例可在干净环境稳定复跑；
本轮只调整测试、验收与文档，不改变产品行为、HTTP 路由、错误码、录制格式或版本号。
