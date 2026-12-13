# P52 回放稳定性扩展：并发回放、断连与时钟跳变

- 分支：`p52-stability-iter`
- 基线：`origin/main@9b4ca4c`（P51 回放对比稳定性已合入）
- 日期：2026-12-13
- 范围：扩展回放稳定性覆盖，修复时钟跳变误判与临时目录残留。

## 1. 目标

P51 修复了 `compare()` 的静止竞态，但回放本身仍有几类稳定性场景没有回归：

1. 同一份录制被多个线程同时回放；
2. 回放与 `compare()` 同时读取同一份录制；
3. 生产端写入录制中途断连，留下半份 JSON；
4. 系统时钟向前/向后跳变，或虚拟化环境暂停后恢复；
5. 回放在真实卡住时仍应超时，而不是无限等待；
6. 录制文件加载后被删除（存储断连）仍能完成内存中的回放；
7. 一次性回放/对比不应在 `/tmp` 累积 `platoon-replay-*` / `platoon-compare-*`。

## 2. 缺陷与修复

### 2.1 时钟跳变被误判为超时

`Replayer._drive_to_end()` 与 `compare._drive_to_rest()` 都使用绝对
`time.monotonic() + timeout` 截止时间。单次轮询跨度因时钟调整或虚拟化暂停而变大时，
仍在推进的回放会被直接判为超时。

新增 `src/platoon/_timing.py::ProgressTimeout`：

- 单次循环跨度超过阈值（默认等于 `timeout`）或为负时视为时钟跳变，重新计时；
- 调用方在录制序号、剩余模型调用或到期人类操作发生变化时调用 `progress()` 重置预算；
- 循环间隔很小且始终没有进展时仍按原有错误码失败（`replay_diverged`）。

### 2.2 并发回放累积临时目录

`Replayer.run()` 会为每次回放创建 `tempfile.mkdtemp(prefix="platoon-replay-")` 作为
`record_dir`，旧实现从不删除。并发回放或反复回放会在 `/tmp` 留下大量空目录。

`Org` 新增 `add_stop_hook()`；回放在启动前注册清理钩子，`Org.stop()` 后删除临时目录。
`compare()` 同样在 `finally` 中清理自己的 `platoon-compare-*` 目录。返回的 `Org`
仍可读取任务、预算与录制快照，也可再次 `export_recording()`。

## 3. 新增回归

`tests/e2e/test_rec_stability.py`（只通过 `platoon.api` 公开契约工作）：

| 用例 | 断言 |
| --- | --- |
| `test_F_REC_002_t_concurrent_replays_of_one_recording_are_isolated` | 4 个线程并发回放同一录制，任务快照完全一致；源录制未被移动/删除 |
| `test_F_REC_002_u_replay_and_compare_can_run_concurrently` | 回放与 `compare()` 并发读取同一录制，回放快照一致且对比无差异 |
| `test_F_REC_002_v_replay_rejects_a_recording_truncated_when_the_producer_disconnects` | 半份 JSON 报 `invalid_recording`；原子替换为完整录制后恢复可回放 |

`tests/unit/test_replay_stability.py`：

| 用例 | 断言 |
| --- | --- |
| `test_drive_to_end_survives_a_forward_clock_jump` | 正向 1 小时跳变后仍完成回放 |
| `test_drive_to_end_survives_a_backward_clock_jump` | 负向 1 小时跳变后仍完成回放 |
| `test_drive_to_end_still_times_out_without_progress` | 无进展时仍报 `replay_diverged`，reason 含“限定时间” |
| `test_drive_to_rest_survives_a_forward_clock_jump` | `compare()` 静止判定同样免疫时钟跳变 |
| `test_loaded_recording_survives_the_source_file_disconnecting` | 加载后删除源文件，回放仍成功 |
| `test_replay_and_compare_clean_up_temporary_directories` | 回放/对比前后临时目录集合不变 |

时钟跳变两条用例在修复前稳定失败（被误判为超时），修复后通过。

## 4. 验证

```bash
PLATOON_PENDING=xfail PYTHONPATH=src python -m pytest tests -q
# 541 passed, 4 skipped

ruff check src tests
ruff format --check src tests
mypy
tools/check_trace.py
tools/check_version.py
tools/check_docs.py --verify-count
```

跳过项为 3 条 Windows/PowerShell 专用用例与 1 条 `platoon.api` 自检。
