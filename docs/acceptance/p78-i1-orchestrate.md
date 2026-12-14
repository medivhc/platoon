# P78 · W-I1 编排自举验收记录（`p78-i1-orchestrate`）

- 分支：`p78-i1-orchestrate`（基于 `origin/main@6aeacbd`，含 P76 / P77）
- 日期：2026-12-14
- 对应 epic：`docs/INTEGRATION.md` 的 I1；功能点：F-AGENT-010、F-REC-004。
- 场景：`docs/specs/integration-scenarios.md`。

P78 把已完成的 W-I1 分支重新落到最新主线：代码与场景保持 W-I1 的外部行为，解决与
P76 / P77 在 CHANGELOG、README、ROADMAP、USER-GUIDE 上的计数冲突，并补齐最新回归证据。

## 交付内容

- 组织声明新增可选 `engine`（`agent-runtime`），非 `scripted` 角色由 agent-runtime
  的 session / turn / message 流程产生决策。
- 启动检查引擎可达性与 Bearer 凭据；不可达或凭据缺失以 `model_unavailable` 失败，
  不回退到其它模型。
- 运行期引擎失败只让当前任务以 `model_unavailable` 失败并通知发起方，组织继续运行。
- 每次引擎调用的 usage 按微美元（`1 USD = 1_000_000` 预算单位）计入预算；引擎返回的
  `X-Trace-Id` 写入模型调用记录。
- 导出录制新增 `trace` 索引：platoon / engine 的 NDJSON 目录、文件、事件数与 trace id，
  以及带 `origin` 的合并关键事件；未开启 trace 时索引为空但导出成功。

## 验收用例

| 场景 | 用例 |
| --- | --- |
| F-AGENT-010-a | `tests/e2e/test_integration_engine.py::test_F_AGENT_010_a_engine_backed_role_delivers_engine_result` |
| F-AGENT-010-b | `tests/e2e/test_integration_engine.py::test_F_AGENT_010_b_unreachable_engine_fails_startup` |
| F-AGENT-010-c | `tests/e2e/test_integration_engine.py::test_F_AGENT_010_c_runtime_engine_failure_is_scoped_to_task` |
| F-AGENT-010-d | `tests/e2e/test_integration_engine.py::test_F_AGENT_010_d_engine_trace_id_is_recorded_and_optional` |
| F-REC-004-a | `tests/e2e/test_integration_engine.py::test_F_REC_004_a_recording_carries_platoon_and_engine_trace` |
| F-REC-004-b | `tests/e2e/test_integration_engine.py::test_F_REC_004_b_recording_exports_empty_trace_index_without_tracing` |

引擎替身：`tests/e2e/harness/fake_agent_runtime.py`（标准库 HTTP 服务，按
agent-runtime 契约返回 session / turn / message 与 `X-Trace-Id`，可注入失败与缺失
trace 标识）。

## 回归结果

- `pytest -q`：`801 passed, 4 skipped`（P77 基线 795 + 本工作包 6 条用例）
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过
- `python tools/check_trace.py`：MVP 覆盖 `51/51`
